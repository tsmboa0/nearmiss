package main

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"math"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// pretend stands in for the project's programs: it only remembers whether they are frozen.
type pretend struct{ frozen bool }

func (p *pretend) Freeze() error  { p.frozen = true; return nil }
func (p *pretend) Release() error { p.frozen = false; return nil }
func (p *pretend) Wait() string   { select {} }

// inside starts an agent and gives both ends of it: a world that walks up and down, and a way to send orders.
func inside(t *testing.T, config string) (*pretend, func(order string) (Report, []float64)) {
	t.Helper()
	var c Config
	if err := json.Unmarshal([]byte(config), &c); err != nil {
		t.Fatal(err)
	}
	folder := t.TempDir()
	shared, err := share(filepath.Join(folder, "shared"))
	if err != nil {
		t.Fatal(err)
	}
	programs := &pretend{}
	agent := newAgent(c, programs, shared)
	world, theirs := net.Pipe()
	go func() { agent.die(agent.answer(theirs).Error()) }()
	go func() { // the queue of projects/queue
		answers := bufio.NewReader(world)
		for waiting := 1; ; {
			fmt.Fprintf(world, "waiting=%d\n", waiting)
			var luck float64
			if _, err := fmt.Fscanln(answers, &luck); err != nil {
				return
			}
			if luck < 1.0/3 {
				waiting++
			} else {
				waiting--
			}
		}
	}()
	return programs, func(order string) (Report, []float64) {
		report := agent.carryOut(json.NewDecoder(strings.NewReader(order)))
		rows := make([]float64, len(report.Rows)/8)
		binary.Read(bytes.NewReader(report.Rows), binary.LittleEndian, rows)
		return report, rows
	}
}

const queue = `{"start": ["x"], "dice": 1}`
const ends = `"failure": "waiting >= 21", "finished": "waiting <= 0"`

func order(name string, from int, bar float64) string {
	return fmt.Sprintf(`{"do": "go", "luck": [{"name": %q, "from": %d}], %s, "score": [{"on": ["waiting"], "lines": [[0, 1]]}], "bar": %v}`, name, from, ends, bar)
}

func TestStandsStillAtTheFirstStepAndAtTheBar(t *testing.T) {
	programs, send := inside(t, queue)
	first, rows := send(`{"do": "wait"}`)
	if first.End != "ready" || first.Step != 0 || len(rows) != 1 || rows[0] != 1 || !programs.frozen {
		t.Fatalf("at the first step: %+v %v, frozen %v", first, rows, programs.frozen)
	}
	for n := 0; ; n++ { // with some names the queue grows to 3 at once, with others it is empty first
		if n == 50 {
			t.Fatal("no luck in fifty names")
		}
		_, send := inside(t, queue)
		send(`{"do": "wait"}`)
		report, rows := send(order(fmt.Sprint("run ", n), 0, 3))
		last := rows[len(rows)-1]
		if report.Step != len(rows) {
			t.Fatalf("%d steps, but %d rows", report.Step, len(rows))
		}
		if report.End == "finished" && last == 0 {
			continue
		}
		if report.End != "bar" || last != 3 || *report.Score != 3 {
			t.Fatalf("at the bar: %+v %v", report, rows)
		}
		return
	}
}

// The heart of it: a run that is copied again and again must be the same as one that gets the same luck in one go.
func TestTheSameLuckGivesTheSameRun(t *testing.T) {
	_, send := inside(t, queue)
	_, whole := send(`{"do": "wait"}`)
	var turns []string
	at := 0
	for part := 0; ; part++ {
		name := fmt.Sprint("part ", part)
		turns = append(turns, fmt.Sprintf(`{"name": %q, "from": %d}`, name, at))
		report, rows := send(fmt.Sprintf(`{"do": "go", "luck": [{"name": %q, "from": %d}], %s, "until": %d}`, name, at, ends, at+2))
		whole = append(whole, rows...)
		at = report.Step
		if report.End == "finished" {
			break
		}
	}
	_, again := inside(t, queue)
	_, rows := again(`{"do": "wait"}`)
	report, rest := again(`{"do": "go", "luck": [` + strings.Join(turns, ", ") + `], ` + ends + `}`)
	rows = append(rows, rest...)
	if report.End != "finished" || fmt.Sprint(rows) != fmt.Sprint(whole) {
		t.Fatalf("in %d parts:  %v\nin one go: %v", len(turns), whole, rows)
	}
}

func TestLuckIsEvenAndDecidedByItsName(t *testing.T) {
	a, b, c := luckOf("a"), luckOf("a"), luckOf("b")
	sum, same, n := 0.0, 0, 100000
	for i := 0; i < n; i++ {
		x, y, z := a.next(), b.next(), c.next()
		if x != y || x < 0 || x >= 1 {
			t.Fatal("the same name gave", x, "and", y)
		}
		if x == z {
			same++
		}
		sum += x
	}
	if mean := sum / float64(n); math.Abs(mean-0.5) > 0.005 || same > 0 {
		t.Fatalf("mean %v, %d numbers shared by two names", mean, same)
	}
}

func TestTheScoreIsTheLastSum(t *testing.T) {
	a := &Agent{names: []string{"x", "y"}, order: Order{Score: []Sum{
		{"larger", []string{"x", "y"}, [][]float64{{0, 1, 0}, {0, 0, 1}}},
		{"score", []string{"larger*larger", "x*y", "larger"}, [][]float64{{1, 2, 0, 0}, {0, 0, 5, -1}}}}}}
	for _, one := range []struct{ x, y, want float64 }{{0, 0, 1}, {1, 2, 9}, {-1, -3, 16}, {3, -5, 19}} {
		if got, err := a.score([]float64{one.x, one.y}); err != nil || *got != one.want {
			t.Errorf("x=%v y=%v: %v, want %v (%v)", one.x, one.y, *got, one.want, err)
		}
	}
}

func TestConditions(t *testing.T) {
	var c Conditions
	if err := json.Unmarshal([]byte(`"wall <= 0 or tilt >= 90"`), &c); err != nil {
		t.Fatal(err)
	}
	names := []string{"tilt", "wall"}
	for _, one := range []struct {
		tilt, wall float64
		want       bool
	}{{0, 1, false}, {0, 0, true}, {90, 1, true}, {0, math.NaN(), true}} {
		if got, err := c.met(names, []float64{one.tilt, one.wall}); err != nil || got != one.want {
			t.Errorf("tilt %v, wall %v: %v %v", one.tilt, one.wall, got, err)
		}
	}
	if _, err := c.met([]string{"tilt"}, []float64{0}); err == nil {
		t.Error("a name that the world never says went unnoticed")
	}
	for _, bad := range []string{`"wall"`, `"wall < 0"`, `"wall <= zero"`, `"wall <= 0 or"`} {
		if err := json.Unmarshal([]byte(bad), &c); err == nil {
			t.Errorf("%s was taken", bad)
		}
	}
}

// The line to Nearmiss can break while a report is on its way. Then Nearmiss asks again.
func TestTheReportStaysUntilTheNextOrder(t *testing.T) {
	_, send := inside(t, queue)
	first, _ := send(`{"do": "wait"}`)
	again := make(chan Report)
	go func() {
		report, _ := send(`{"do": "wait"}`)
		again <- report
	}()
	select {
	case report := <-again:
		if fmt.Sprint(report) != fmt.Sprint(first) {
			t.Fatalf("first %+v, and then %+v", first, report)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("only the first one who asked got an answer")
	}
	if report, _ := send(`{"do": "go", "until": 1}`); report.End != "until" || report.Step != 1 {
		t.Fatalf("after the next order: %+v", report)
	}
}

func TestSaysWhatIsWrong(t *testing.T) {
	_, send := inside(t, queue)
	send(`{"do": "wait"}`)
	for _, order := range []string{`{"do": "go", "failure": "wall <= 0"}`, `{"do": "go"}`, `{"do": "wait"}`} {
		if report, _ := send(order); report.End != "died" || !strings.Contains(report.Error, `"wall"`) {
			t.Fatalf("%s: %+v", order, report)
		}
	}
}

// Nearmiss works the same scores out from the runs it has, in Python, and has a test with the same example.
func TestNearmissAgreesOnTheScore(t *testing.T) {
	var said struct {
		Names  []string
		Score  []Sum
		Rows   [][]float64
		Scores []float64
	}
	file, err := os.ReadFile("testdata/score.json")
	if err == nil {
		err = json.Unmarshal(file, &said)
	}
	if err != nil {
		t.Fatal(err)
	}
	a := &Agent{names: said.Names, order: Order{Score: said.Score}}
	for i, row := range said.Rows {
		if got, err := a.score(row); err != nil || math.Abs(*got-said.Scores[i]) > 1e-9*math.Abs(said.Scores[i]) {
			t.Errorf("row %d: %v, want %v (%v)", i, *got, said.Scores[i], err)
		}
	}
}
