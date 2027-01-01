//go:build !linux

package main

import "errors"

// The agent runs on Linux only. This lets its other parts be built and tested anywhere.

var errLinux = errors.New("the agent needs Linux")

func start(Config, string) (Programs, error) { return nil, errLinux }
func mount(string, string) error             { return errLinux }
func comeFirst() error                       { return errLinux }
