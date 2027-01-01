// Command navigator takes the drone down the street: up to 15 metres, and then north at 5 metres a second, in the middle.
// It stands in for the software that a drone company would write itself, and it knows nothing about Nearmiss.
//
// It never looks at a clock. All it goes by is the time in the autopilot's own messages.
package main

import (
	"log"

	"nearmiss/projects/drone/mavlink"
)

const (
	height = 15.0 // metres
	speed  = 5.0  // metres a second
)

func main() {
	autopilot, err := mavlink.Listen(14540)
	if err != nil {
		log.Fatal(err)
	}
	var underway bool
	var along, before, asked float64 // how far up the street it should be, the time of the last message, and of the last request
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
		case underway:
			along += speed * (now - before)
			be(autopilot, along, speed)
		case up > height-0.5:
			underway = true
			be(autopilot, 0, speed)
		default:
			be(autopilot, 0, 0)
			if up < 1 && now-asked > 2 { // it refuses until it knows well enough where it is
				asked = now
				autopilot.Send(&mavlink.Command{ID: 176, Params: [7]float32{1, 6}, System: 1, Component: 1}) // follow this program
				autopilot.Send(&mavlink.Command{ID: 400, Params: [7]float32{1}, System: 1, Component: 1})    // start the motors
			}
		}
		before = now
	}
}

// be asks the drone to be so many metres up the street, in the middle and at its height, moving at this speed.
func be(autopilot *mavlink.Link, along, speed float64) {
	const onlyPlaceSpeedAndHeading = 0b100111000000
	autopilot.Send(&mavlink.SetPosition{X: float32(along), Z: -height, VX: float32(speed),
		Ignore: onlyPlaceSpeedAndHeading, System: 1, Component: 1, Frame: 1})
}
