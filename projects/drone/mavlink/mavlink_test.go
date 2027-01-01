package mavlink

import (
	"encoding/hex"
	"reflect"
	"testing"
)

func TestWhatIsBuiltCanBeRead(t *testing.T) {
	for _, message := range []any{
		&LocalPosition{BootMS: 7, X: 1, VZ: -2},
		&TrueState{TimeUS: 1 << 40, Q: [4]float32{1, 0, 0, 0}, Lat: 473977420, VY: -300, ZAcc: 5},
		&SetPosition{Z: -15, Ignore: 0b100111000000, System: 1, Component: 1, Frame: 1},
		&Command{ID: 400, Params: [7]float32{1}, System: 1, Component: 1},
		&SetParam{Value: 3.5, System: 1, Component: 1, Name: [16]byte{'S', 'I', 'H'}, Kind: float},
	} {
		frame := build(message, 9)
		again, rest := parse(append(append([]byte{}, frame...), 1, 2, 3))
		if !reflect.DeepEqual(message, again) || len(rest) != 3 {
			t.Errorf("sent %+v, got %+v and %d bytes more", message, again, len(rest))
		}
		frame[len(frame)-3] ^= 1
		if damaged, _ := parse(frame); damaged != nil {
			t.Errorf("a damaged message was taken: %+v", damaged)
		}
	}
}

// The same message, built by pymavlink, the reference implementation.
func TestSpeaksLikeTheReference(t *testing.T) {
	const reference = "fd21000000ffbe4c00000000803f0000000000000000000000000000000000000000000000009001010101f9c4"
	frame := build(&Command{ID: 400, Params: [7]float32{1}, System: 1, Component: 1, Confirmation: 1}, 0)
	if got := hex.EncodeToString(frame); got != reference {
		t.Errorf("\n got %s\nwant %s", got, reference)
	}
}
