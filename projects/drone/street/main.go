// Command street is the world that the drone flies in: a street, with gusts that push it sideways.
//
// The autopilot's own simulator does the flying, but its wind only changes when it is told to. So ten times a second, this
// program looks where the drone really is, tells Nearmiss, and turns the luck it gets back into the next bit of wind. Settings
// that come with the luck, such as MPC_TILTMAX_AIR=60, go to PX4. Where the walls are is written in nearmiss.toml.
package main

import (
	"bufio"
	"fmt"
	"log"
	"math"
	"net"
	"os"
	"strconv"
	"strings"

	"nearmiss/projects/drone/mavlink"
)

const (
	memory   = 2.0       // seconds that a gust lasts, as a rule
	earth    = 6371000.0 // the radius that PX4 uses, in metres
	perStep  = 0.1       // seconds
	overhead = 14.5      // metres; the run begins once the drone is this high
)

func main() {
	strength := number(os.Getenv("GUSTS")) // their spread, in metres a second

	autopilot, err := mavlink.Listen(19410)
	if err != nil {
		log.Fatal(err)
	}
	nearmiss, err := net.Dial("unix", "/run/nearmiss/world")
	if err != nil {
		log.Fatal(err)
	}
	answers := bufio.NewReader(nearmiss)

	var start *mavlink.TrueState
	var gust float64 // the wind from the west, in metres a second: it pushes the drone east, to the right
	steps := -1
	for {
		message, err := autopilot.Next()
		if err != nil {
			log.Fatal(err)
		}
		now, ok := message.(*mavlink.TrueState)
		if !ok {
			continue
		}
		if start == nil {
			start = now
		}
		north := metres(now.Lat - start.Lat)
		east := metres(now.Lon-start.Lon) * math.Cos(float64(start.Lat)*1e-7*math.Pi/180)
		up := float64(now.Alt-start.Alt) / 1000
		if steps < 0 && up < overhead {
			continue
		}
		steps++ // the message has no time in it, but it comes exactly ten times in every second of the simulation

		w, x, y, z := float64(now.Q[0]), float64(now.Q[1]), float64(now.Q[2]), float64(now.Q[3])
		lean := math.Atan2(2*(w*x+y*z), 1-2*(x*x+y*y)) // to the right
		fmt.Fprintf(nearmiss, "time=%.1f along=%.3f east=%.3f up=%.3f drift=%.2f lean=%.4f gust=%.4f qw=%.4f qx=%.4f qy=%.4f qz=%.4f\n",
			float64(steps)*perStep, north, east, up, float64(now.VY)/100, lean, gust, w, x, y, z)
		answer, err := answers.ReadString('\n')
		if err != nil {
			log.Fatal(err)
		}
		words := strings.Fields(answer)

		// The gusts wander about zero. Every step keeps most of the last gust and adds something new.
		keep := math.Exp(-perStep / memory)
		gust = keep*gust + strength*math.Sqrt(1-keep*keep)*bell(number(words[0]), number(words[1]))
		settings := append([]string{fmt.Sprintf("SIH_WIND_E=%g", -gust)}, words[2:]...) // PX4 counts wind by where it comes from
		for _, setting := range settings {
			name, value, _ := strings.Cut(setting, "=")
			if err := autopilot.Set(name, number(value)); err != nil {
				log.Fatal(err)
			}
		}
	}
}

// bell turns two even random numbers into one that is bell-shaped about zero, with a spread of 1 (Box and Muller, 1958).
func bell(a, b float64) float64 {
	return math.Sqrt(-2*math.Log(1-a)) * math.Cos(2*math.Pi*b)
}

func metres(angle int32) float64 { return float64(angle) * 1e-7 * math.Pi / 180 * earth }

func number(text string) float64 {
	value, err := strconv.ParseFloat(text, 64)
	if err != nil {
		log.Fatal(err)
	}
	return value
}
