// Command agent is the helper that Nearmiss puts into every machine.
//
// It starts the project's programs, hands out their luck, watches how close a run is to failing, and makes everything
// stand still at the moment Nearmiss asks for. It speaks to two sides, each over a socket of its own:
//
//	/run/nearmiss/world    the program that moves the world. For every step it writes one line that says how things are,
//	                       such as "wall=4.2 speed=0.7", and reads one line back: this step's luck, as random numbers
//	                       from 0 to 1.
//	/run/nearmiss/control  Nearmiss. It writes one order as a line of JSON, and reads one report, which comes when
//	                       everything stands still again.
//
// To make the world stand still, the agent just doesn't answer it. Programs that wouldn't wait for an answer are frozen.
// That is when Nearmiss takes its snapshot. In every copy, the agent then gets a new order, with new luck.
package main

import (
	"encoding/json"
	"fmt"
	"net"
	"os"
	"path/filepath"
)

const home = "/run/nearmiss"

// Config is what the project file says about the inside of the machine.
type Config struct {
	Start []string          `json:"start"` // the command that starts the project's programs
	Env   map[string]string `json:"env"`   // variables for it
	Dice  int               `json:"dice"`  // how many random numbers the world gets for every step
	Last  string            `json:"last"`  // the thread that moves the world, if it doesn't wait for our answer
	Rand  bool              `json:"rand"`  // give the programs their own rand() from our luck as well
	Luck  string            `json:"luck"`  // whose luck they have until the first order
}

func main() {
	if err := work(); err != nil {
		fmt.Fprintln(os.Stderr, "nearmiss agent:", err)
		os.Exit(1)
	}
}

func work() error {
	if len(os.Args) != 2 {
		return fmt.Errorf("usage: agent CONFIG.json")
	}
	text, err := os.ReadFile(os.Args[1])
	if err != nil {
		return err
	}
	var config Config
	if err := json.Unmarshal(text, &config); err != nil {
		return fmt.Errorf("%s: %w", os.Args[1], err)
	}
	if err := os.MkdirAll(home, 0o755); err != nil {
		return err
	}
	if config.Last != "" {
		if err := comeFirst(); err != nil {
			return fmt.Errorf("putting the threads in order: %w", err)
		}
	}
	if err := mount("tmpfs", home); err != nil { // nothing in here ever waits for a disk
		return err
	}
	world, err := listen("world")
	if err != nil {
		return err
	}
	control, err := listen("control")
	if err != nil {
		return err
	}
	path := filepath.Join(home, "shared")
	shared, err := share(path)
	if err != nil {
		return err
	}
	shared.Luck = luckOf("rand " + config.Luck)
	programs, err := start(config, path)
	if err != nil {
		return fmt.Errorf("starting %q: %w", config.Start, err)
	}
	agent := newAgent(config, programs, shared)
	go agent.obey(control)
	go func() { agent.die(programs.Wait()) }()
	agent.attend(world)
	return nil
}

func listen(name string) (net.Listener, error) {
	path := filepath.Join(home, name)
	os.Remove(path)
	return net.Listen("unix", path)
}
