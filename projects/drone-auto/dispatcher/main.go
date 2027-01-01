// Command dispatcher makes the drone take off, and tells PX4 once where to go: 400 metres up the street. Everything else is PX4's
// own business, also the speed, which is 5 metres a second unless somebody sets another one.
//
// It stands in for the navigator of the other drone, and like that one it goes by the time in the autopilot's own messages.
package main

import (
	"log"
	"math"

	"nearmiss/projects/drone/mavlink"
)

const (
	lat, lon  = 47.397742, 8.545594       // where PX4's simulator puts the drone
	further   = 400.0                     // metres north of there. The run is over after 300.
	perDegree = 6371000.0 * math.Pi / 180 // metres
	climbed   = 14.5                      // metres; then it may go. PX4 stops at 15, see nearmiss.toml.
)

func main() {
	autopilot, err := mavlink.Listen(14540)
	if err != nil {
		log.Fatal(err)
	}
	same := float32(math.NaN()) // what PX4 takes for "leave that as it is"
	var asked float64           // when it was last asked to take off
	var underway bool
	for {
		message, err := autopilot.Next()
		if err != nil {
			log.Fatal(err)
		}
		here, ok := message.(*mavlink.LocalPosition)
		if !ok {
			continue
		}
		now, up := float64(here.BootMS)/1000, -float64(here.Z)
		switch {
		case up < 0.5 && now-asked > 5: // it refuses until it knows well enough where it is
			asked = now
			tell(autopilot, 22, same, same, same, same, same, same, same) // take off
			tell(autopilot, 400, 1)                                       // start the motors
		case up > climbed && !underway:
			underway = true
			tell(autopilot, 192, -1, 1, 0, same, float32(lat+further/perDegree), lon, same) // go there
		}
	}
}

func tell(autopilot *mavlink.Link, what uint16, how ...float32) {
	command := &mavlink.Command{ID: what, System: 1, Component: 1}
	copy(command.Params[:], how)
	autopilot.Send(command)
}
