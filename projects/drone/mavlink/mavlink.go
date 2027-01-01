// Package mavlink speaks the few words of MAVLink, the language of drones, that the street and the navigator need.
package mavlink

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"net"
)

// LocalPosition is where the autopilot believes it is: metres north, east and down of where it started, and its speed.
type LocalPosition struct {
	BootMS              uint32
	X, Y, Z, VX, VY, VZ float32
}

// TrueState is where the drone really is, which only a simulator can know.
type TrueState struct {
	TimeUS                             uint64     // PX4 leaves it empty
	Q                                  [4]float32 // how it is turned: a quaternion, w first
	RollSpeed, PitchSpeed, YawSpeed    float32
	Lat, Lon, Alt                      int32 // in 1e-7 degrees, and millimetres above the sea
	VX, VY, VZ                         int16 // cm/s
	IndicatedAirspeed, TrueAirspeed    uint16
	XAcceleration, YAcceleration, ZAcc int16
}

// SetPosition tells the autopilot where to be. Ignore has one bit for each number that is not meant.
type SetPosition struct {
	BootMS                                        uint32
	X, Y, Z, VX, VY, VZ, AX, AY, AZ, Yaw, YawRate float32
	Ignore                                        uint16
	System, Component, Frame                      uint8
}

// Command tells it to do something once.
type Command struct {
	Params                          [7]float32
	ID                              uint16
	System, Component, Confirmation uint8
}

// SetParam changes one of its settings.
type SetParam struct {
	Value             float32
	System, Component uint8
	Name              [16]byte
	Kind              uint8
}

const float = 9 // the kind of a setting that is a float32

// Each kind of message has a number, and a byte that makes sure both sides mean the same by it.
var kinds = map[uint32]struct {
	extra byte
	empty func() any
}{
	23:  {168, func() any { return new(SetParam) }},
	32:  {185, func() any { return new(LocalPosition) }},
	76:  {152, func() any { return new(Command) }},
	84:  {143, func() any { return new(SetPosition) }},
	115: {4, func() any { return new(TrueState) }},
}

func number(message any) uint32 {
	switch message.(type) {
	case *SetParam:
		return 23
	case *LocalPosition:
		return 32
	case *Command:
		return 76
	case *SetPosition:
		return 84
	case *TrueState:
		return 115
	}
	panic(fmt.Sprintf("no number for %T", message))
}

// A Link is our end of a conversation with the autopilot, over UDP.
type Link struct {
	conn     net.PacketConn
	peer     net.Addr
	sent     byte
	packet   [2048]byte
	rest     []byte // what we haven't looked at yet of the last packet
	received int
}

// Listen waits for the autopilot at a port of this machine.
func Listen(port int) (*Link, error) {
	conn, err := net.ListenPacket("udp4", fmt.Sprintf("127.0.0.1:%d", port))
	return &Link{conn: conn}, err
}

// Next waits for the next message of a kind that this package knows.
func (l *Link) Next() (any, error) {
	for {
		for len(l.rest) > 0 {
			var message any
			message, l.rest = parse(l.rest)
			if message != nil {
				return message, nil
			}
		}
		n, peer, err := l.conn.ReadFrom(l.packet[:])
		if err != nil {
			return nil, err
		}
		l.peer, l.rest = peer, l.packet[:n]
	}
}

// Send sends a message to whoever we last heard from.
func (l *Link) Send(message any) error {
	frame := build(message, l.sent)
	l.sent++
	_, err := l.conn.WriteTo(frame, l.peer)
	return err
}

// Set changes one of the autopilot's settings.
func (l *Link) Set(name string, value float64) error {
	message := &SetParam{Value: float32(value), System: 1, Component: 1, Kind: float}
	copy(message.Name[:], name)
	return l.Send(message)
}

// parse takes the first message off some bytes, or gives nil if it is damaged or of no interest.
func parse(data []byte) (message any, rest []byte) {
	const head = 10
	if data[0] != 0xfd || len(data) < head+2 || len(data) < head+int(data[1])+2 {
		return nil, data[1:]
	}
	length := int(data[1])
	end := head + length + 2
	rest = data[end:]
	if data[2]&1 != 0 { // signed: 13 more bytes, which we don't check
		rest = rest[min(13, len(rest)):]
	}
	id := uint32(data[7]) | uint32(data[8])<<8 | uint32(data[9])<<16
	kind, known := kinds[id]
	if !known || binary.LittleEndian.Uint16(data[end-2:]) != checksum(data[1:head+length], kind.extra) {
		return nil, rest
	}
	message = kind.empty()
	whole := make([]byte, binary.Size(message)) // zeros at the end of a message are not sent
	copy(whole, data[head:head+length])
	binary.Read(bytes.NewReader(whole), binary.LittleEndian, message)
	return message, rest
}

func build(message any, sequence byte) []byte {
	id := number(message)
	size := binary.Size(message)
	frame := bytes.NewBuffer([]byte{0xfd, byte(size), 0, 0, sequence, 255, 190, byte(id), byte(id >> 8), byte(id >> 16)})
	binary.Write(frame, binary.LittleEndian, message)
	return binary.LittleEndian.AppendUint16(frame.Bytes(), checksum(frame.Bytes()[1:], kinds[id].extra))
}

func checksum(data []byte, extra byte) uint16 {
	sum := uint16(0xffff)
	add := func(b byte) {
		b ^= byte(sum)
		b ^= b << 4
		sum = sum>>8 ^ uint16(b)<<8 ^ uint16(b)<<3 ^ uint16(b)>>4
	}
	for _, b := range data {
		add(b)
	}
	add(extra)
	return sum
}
