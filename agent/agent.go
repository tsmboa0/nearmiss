package main

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"slices"
	"strconv"
	"strings"
)

// An Order says how a run goes on from where it stands still, and where it is to stand still again.
type Order struct {
	Do       string     `json:"do"`       // "go", or "wait" to hear how it stands, which does no harm
	Luck     []Turn     `json:"luck"`     // whose luck the run has
	Failure  Conditions `json:"failure"`  // when it has failed
	Finished Conditions `json:"finished"` // when it is over and nothing happened
	Score    []Sum      `json:"score"`    // how close it is to a failure: the last of these sums
	Bar      *float64   `json:"bar"`      // stand still once the score reaches this
	Until    *int       `json:"until"`    // or at this step
	Say      string     `json:"say"`      // something to tell the world with its next luck, such as a setting to try
}

// A Sum is the largest of a few weighted sums of what it is made on: the world's numbers, sums before it, or products such as
// east*gust. Every line has a number to begin with, and then one weight for each of them.
type Sum struct {
	Name  string      `json:"name"`
	On    []string    `json:"on"`
	Lines [][]float64 `json:"lines"`
}

// A Turn gives the run a new row of luck from one of its steps on.
type Turn struct {
	Name string `json:"name"`
	From int    `json:"from"`
}

// A Report says where a run stands still, why, and how it got there.
type Report struct {
	End   string   `json:"end"`   // ready (the first step), bar, until, failed, finished, or died
	Step  int      `json:"step"`  // the step it stands at; the first one is 0
	Score *float64 `json:"score"` // its score there
	Names []string `json:"names"` // what the world says at every step
	Rows  []byte   `json:"rows"`  // that, for every step since the order: float64s in a row, the lowest byte first
	Drawn uint64   `json:"drawn"` // how many numbers the programs took from their own rand()
	Error string   `json:"error,omitempty"`
}

// Programs are the things the project started.
type Programs interface {
	Freeze() error
	Release() error
	Wait() string // until they end by themselves, which they shouldn't
}

type Agent struct {
	config   Config
	programs Programs
	shared   *Shared
	luck     Luck
	order    Order
	step     int
	names    []string
	rows     []byte
	orders   chan Order
	reports  chan Report
}

func newAgent(config Config, programs Programs, shared *Shared) *Agent {
	return &Agent{config: config, programs: programs, shared: shared, step: -1, orders: make(chan Order), reports: make(chan Report)}
}

// attend answers the world, one step after the other, for as long as there is a world.
func (a *Agent) attend(world net.Listener) {
	conn, err := world.Accept()
	if err == nil {
		err = a.answer(conn)
	}
	a.die(err.Error())
}

// die tells whoever asks, now or later, what went wrong. The machine is of no more use, and no order can change that.
func (a *Agent) die(why string) {
	for {
		a.stand(Report{End: "died", Step: a.step, Names: a.names, Rows: a.rows, Error: why})
	}
}

// stand gives the report to everybody who asks for it, until an order comes. The line to Nearmiss can break while a report is
// on its way, so one that was given is not gone.
func (a *Agent) stand(report Report) Order {
	for {
		select {
		case a.reports <- report:
		case order := <-a.orders:
			return order
		}
	}
}

func (a *Agent) answer(conn io.ReadWriter) error {
	in := bufio.NewReader(conn)
	for {
		line, err := in.ReadString('\n')
		if err != nil {
			return fmt.Errorf("the world went away: %w", err)
		}
		stood, err := a.take(line)
		if err != nil {
			return err
		}
		// The answer goes out first, and only then is anything released. So no program runs on for even a moment without it.
		if _, err := io.WriteString(conn, a.dice()); err != nil {
			return err
		}
		if stood {
			if err := a.programs.Release(); err != nil {
				return err
			}
		}
	}
}

// take takes in one step. If the run is to stand still here, it freezes everything, reports, and waits for the next order.
// A snapshot is taken while it waits, so whatever comes after the wait may happen in a copy.
func (a *Agent) take(line string) (stood bool, err error) {
	values, err := a.read(line)
	if err != nil {
		return false, err
	}
	a.step++
	for _, v := range values {
		a.rows = binary.LittleEndian.AppendUint64(a.rows, math.Float64bits(v))
	}
	if a.config.Last != "" && a.shared.last == 0 {
		return false, fmt.Errorf("no thread is called %q", a.config.Last)
	}
	end, score, err := a.judge(values)
	if err != nil {
		return false, err
	}
	if end == "" {
		a.turn()
		return false, nil
	}
	if err := a.programs.Freeze(); err != nil {
		return false, err
	}
	a.order = a.stand(Report{End: end, Step: a.step, Score: score, Names: a.names, Rows: a.rows, Drawn: a.shared.count})
	a.rows = nil
	a.turn()
	return true, nil
}

// read takes "wall=4.2 speed=0.7" apart. The world says the same names every time, in the same order.
func (a *Agent) read(line string) ([]float64, error) {
	words := strings.Fields(line)
	first := a.names == nil
	values := make([]float64, len(words))
	for i, word := range words {
		name, number, _ := strings.Cut(word, "=")
		value, err := strconv.ParseFloat(number, 64)
		if err != nil {
			return nil, fmt.Errorf("the world said %q, which is not like wall=4.2", word)
		}
		if first {
			a.names = append(a.names, name)
		} else if i >= len(a.names) || a.names[i] != name {
			return nil, fmt.Errorf("the world said %q, after saying %q before", line, a.names)
		}
		values[i] = value
	}
	if len(values) != len(a.names) || len(values) == 0 {
		return nil, fmt.Errorf("the world said %q, after saying %q before", line, a.names)
	}
	return values, nil
}

// judge says why the run is to stand still here, if it is, and what its score is.
func (a *Agent) judge(values []float64) (end string, score *float64, err error) {
	if score, err = a.score(values); err != nil {
		return "", nil, err
	}
	failed, err := a.order.Failure.met(a.names, values)
	if err != nil {
		return "", nil, err
	}
	finished, err := a.order.Finished.met(a.names, values)
	if err != nil {
		return "", nil, err
	}
	switch {
	case a.step == 0:
		end = "ready"
	case failed:
		end = "failed"
	case finished:
		end = "finished"
	case a.order.Bar != nil && score != nil && *score >= *a.order.Bar:
		end = "bar"
	case a.order.Until != nil && a.step >= *a.order.Until:
		end = "until"
	}
	return end, score, nil
}

func (a *Agent) score(values []float64) (*float64, error) {
	if len(a.order.Score) == 0 {
		return nil, nil
	}
	names, values := slices.Clone(a.names), slices.Clone(values)
	for _, one := range a.order.Score {
		value, err := one.of(names, values)
		if err != nil {
			return nil, err
		}
		names, values = append(names, one.Name), append(values, value)
	}
	return &values[len(values)-1], nil
}

func (s Sum) of(names []string, values []float64) (float64, error) {
	products := make([]float64, len(s.On))
	for i, on := range s.On {
		products[i] = 1
		for _, name := range strings.Split(on, "*") {
			at := slices.Index(names, name)
			if at < 0 {
				return 0, fmt.Errorf("the world never says %q, only %q", name, names)
			}
			products[i] *= values[at]
		}
	}
	best := math.Inf(-1)
	for _, line := range s.Lines {
		if len(line) != len(products)+1 {
			return 0, fmt.Errorf("a line of %q has %d numbers for %q", s.Name, len(line), s.On)
		}
		sum := line[0]
		for i, product := range products {
			sum += line[i+1] * product
		}
		best = max(best, sum)
	}
	return best, nil
}

// turn gives the run the luck that starts at this step, if one does.
func (a *Agent) turn() {
	for _, t := range a.order.Luck {
		if t.From == a.step {
			a.luck = luckOf(t.Name)
			a.shared.Luck = luckOf("rand " + t.Name)
		}
	}
}

// dice is this step's luck, as the world reads it.
func (a *Agent) dice() string {
	words := make([]string, a.config.Dice)
	for i := range words {
		words[i] = strconv.FormatFloat(a.luck.next(), 'g', -1, 64)
	}
	if a.order.Say != "" {
		words = append(words, a.order.Say)
		a.order.Say = "" // once is enough
	}
	return strings.Join(words, " ") + "\n"
}

// obey takes Nearmiss's orders, one for each connection.
func (a *Agent) obey(control net.Listener) {
	for {
		conn, err := control.Accept()
		if errors.Is(err, net.ErrClosed) {
			return
		}
		if err == nil {
			go func() {
				defer conn.Close()
				report := a.carryOut(json.NewDecoder(conn))
				json.NewEncoder(conn).Encode(report)
			}()
		}
	}
}

func (a *Agent) carryOut(in *json.Decoder) Report {
	var order Order
	if err := in.Decode(&order); err != nil {
		return Report{End: "refused", Error: err.Error()}
	}
	if order.Do == "go" {
		a.orders <- order // as soon as everything stands still
	}
	return <-a.reports // and as soon as it does again
}
