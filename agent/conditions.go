package main

import (
	"encoding/json"
	"fmt"
	"slices"
	"strconv"
	"strings"
)

// Conditions are what the project file calls a failure or an end, such as "wall <= 0 or height <= 0.3".
type Conditions []condition

type condition struct {
	name  string
	op    string
	limit float64
}

// UnmarshalJSON reads them the way people write them.
func (c *Conditions) UnmarshalJSON(text []byte) error {
	var said string
	if err := json.Unmarshal(text, &said); err != nil {
		return err
	}
	*c = nil
	if said == "" {
		return nil
	}
	for _, one := range strings.Split(said, " or ") {
		word := strings.Fields(one)
		if len(word) != 3 || !slices.Contains([]string{"<=", ">="}, word[1]) {
			return fmt.Errorf("%q is not like \"wall <= 0\"", one)
		}
		limit, err := strconv.ParseFloat(word[2], 64)
		if err != nil {
			return fmt.Errorf("%q is not a number", word[2])
		}
		*c = append(*c, condition{word[0], word[1], limit})
	}
	return nil
}

// met says whether one of them holds. A number that isn't one (NaN) counts as met: whatever it was has broken down.
func (c Conditions) met(names []string, values []float64) (bool, error) {
	for _, one := range c {
		i := slices.Index(names, one.name)
		if i < 0 {
			return false, fmt.Errorf("the world never says %q, only %s", one.name, strings.Join(names, ", "))
		}
		if one.op == "<=" && !(values[i] > one.limit) || one.op == ">=" && !(values[i] < one.limit) {
			return true, nil
		}
	}
	return false, nil
}
