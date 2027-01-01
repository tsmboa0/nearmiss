package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

// group is everything the project started, in a cgroup of its own. So all of it can be frozen at once, whatever it is.
type group struct {
	folder  string
	command *exec.Cmd
}

func start(config Config, shared string) (*group, error) {
	root := filepath.Join(home, "cgroup")
	if err := mount("cgroup2", root); err != nil {
		return nil, err
	}
	g := &group{folder: filepath.Join(root, "project")}
	if err := os.MkdirAll(g.folder, 0o755); err != nil {
		return nil, err
	}
	folder, err := os.Open(g.folder)
	if err != nil {
		return nil, err
	}
	defer folder.Close()
	g.command = exec.Command(config.Start[0], config.Start[1:]...)
	g.command.Stdout, g.command.Stderr = os.Stdout, os.Stderr
	g.command.SysProcAttr = &syscall.SysProcAttr{UseCgroupFD: true, CgroupFD: int(folder.Fd()), Setsid: true}
	g.command.Env = os.Environ()
	for name, value := range config.Env {
		g.command.Env = append(g.command.Env, name+"="+value)
	}
	if config.Rand || config.Last != "" {
		g.command.Env = append(g.command.Env, "LD_PRELOAD=/nearmiss/preload.so", "NEARMISS_SHARED="+shared, "NEARMISS_LAST="+config.Last)
	}
	return g, g.command.Start()
}

func (g *group) Wait() string {
	err := g.command.Wait()
	return fmt.Sprintf("the start command ended (%v)", err)
}

// Freeze stops every thread of the project where it is. When it answers, none of them runs any more.
func (g *group) Freeze() error {
	if err := g.freeze("1"); err != nil {
		return err
	}
	for end := time.Now().Add(10 * time.Second); time.Now().Before(end); time.Sleep(20 * time.Microsecond) {
		events, err := os.ReadFile(filepath.Join(g.folder, "cgroup.events"))
		if err != nil {
			return err
		}
		if strings.Contains(string(events), "frozen 1") {
			return nil
		}
	}
	return fmt.Errorf("the programs didn't freeze within ten seconds")
}

func (g *group) Release() error { return g.freeze("0") }

func (g *group) freeze(state string) error {
	return os.WriteFile(filepath.Join(g.folder, "cgroup.freeze"), []byte(state), 0)
}

func mount(kind, folder string) error {
	if err := os.MkdirAll(folder, 0o755); err != nil {
		return err
	}
	if err := syscall.Mount("none", folder, kind, 0, ""); err != nil && err != syscall.EBUSY {
		return fmt.Errorf("mounting %s: %w", kind, err)
	}
	return nil
}

// comeFirst gives the agent, and everything it starts from now on, a real-time priority. The machine has one processor, and a
// real-time thread that has something to do always comes before a thread without that priority. The thread that moves the world
// loses it as soon as it starts, see preload/preload.c. So it can only move the world on once everybody else has nothing left
// to do, and no thread ever misses its turn.
//
// Linux has two rules that would let the last thread through anyway when it has waited for most of a second. On a busy server
// that can happen at any moment, so both are switched off.
func comeFirst() error {
	const fifo = 1 // what the kernel calls SCHED_FIFO
	if policy, _, err := syscall.RawSyscall(syscall.SYS_SCHED_GETSCHEDULER, 0, 0, 0); err == 0 && policy == fifo {
		return nil // this is the second start, see below
	}
	os.WriteFile("/proc/sys/kernel/sched_rt_runtime_us", []byte("-1"), 0) // older kernels
	debug := filepath.Join(home, "debug")
	if err := mount("debugfs", debug); err != nil {
		return err
	}
	servers, _ := filepath.Glob(filepath.Join(debug, "sched/fair_server/cpu*/runtime")) // since 6.12
	for _, server := range servers {
		if err := os.WriteFile(server, []byte("0"), 0); err != nil {
			return err
		}
	}
	if err := syscall.Unmount(debug, 0); err != nil {
		return err
	}
	// A new thread inherits its priority. This program already has several threads, so it sets its own and starts over.
	if err := schedule(0, fifo, 1); err != nil {
		return err
	}
	return syscall.Exec("/proc/self/exe", os.Args, os.Environ())
}

func schedule(thread, policy int, priority int32) error {
	_, _, err := syscall.RawSyscall(syscall.SYS_SCHED_SETSCHEDULER, uintptr(thread), uintptr(policy), uintptr(unsafe.Pointer(&priority)))
	if err != 0 {
		return fmt.Errorf("priority of thread %d: %w", thread, err)
	}
	return nil
}
