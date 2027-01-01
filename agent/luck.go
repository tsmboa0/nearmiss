package main

import (
	"crypto/sha256"
	"encoding/binary"
	"os"
	"syscall"
	"unsafe"
)

// Luck is an endless row of random numbers that a name decides: the same name always gives the same row. So a run can be
// had again, exactly, by using its name again.
type Luck struct{ key, count uint64 }

func luckOf(name string) Luck {
	sum := sha256.Sum256([]byte(name))
	return Luck{key: binary.LittleEndian.Uint64(sum[:])}
}

// next is a random number from 0 to 1, and never 1 itself.
func (l *Luck) next() float64 {
	l.count++
	return float64(mix(l.key+l.count*0x9e3779b97f4a7c15)>>11) / (1 << 53)
}

// mix is SplitMix64. preload/preload.c has the same one.
func mix(x uint64) uint64 {
	x = (x ^ x>>30) * 0xbf58476d1ce4e5b9
	x = (x ^ x>>27) * 0x94d049bb133111eb
	return x ^ x>>31
}

// Shared is a bit of memory that the agent shares with the programs, through the library that is slipped under them.
// preload/preload.c has the same one.
type Shared struct {
	Luck         // answers their calls to rand()
	last  uint32 // 1 once the thread that moves the world has been put behind all the others
	steps uint32 // how far that thread has come
}

func share(path string) (*Shared, error) {
	file, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o666)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	if err := file.Truncate(int64(os.Getpagesize())); err != nil {
		return nil, err
	}
	memory, err := syscall.Mmap(int(file.Fd()), 0, os.Getpagesize(), syscall.PROT_READ|syscall.PROT_WRITE, syscall.MAP_SHARED)
	if err != nil {
		return nil, err
	}
	return (*Shared)(unsafe.Pointer(&memory[0])), nil
}
