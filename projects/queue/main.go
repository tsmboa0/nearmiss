// A server that handles requests twice as fast as they arrive. One request is waiting. The run is over when none is left,
// and has failed when 21 are waiting. This is all it takes to put a program under Nearmiss: say how things are, and take the
// random numbers that come back instead of drawing your own.
package main

import (
	"bufio"
	"fmt"
	"log"
	"net"
)

func main() {
	nearmiss, err := net.Dial("unix", "/run/nearmiss/world")
	if err != nil {
		log.Fatal(err)
	}
	answers := bufio.NewReader(nearmiss)
	for waiting := 1; ; {
		fmt.Fprintf(nearmiss, "waiting=%d\n", waiting)
		var luck float64
		if _, err := fmt.Fscanln(answers, &luck); err != nil {
			log.Fatal(err)
		}
		if luck < 1.0/3 {
			waiting++ // a request comes in
		} else {
			waiting-- // one is done
		}
	}
}
