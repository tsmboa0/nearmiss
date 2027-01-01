# Builds everything that goes into the machines, for Linux on x86-64.
#
# It happens in a container, whose Go and C compiler are the same everywhere. So everybody gets the same programs, to the last
# byte, and the runs of different computers can be counted together. Without Docker, `make programs` uses your own compilers.
CONTAINER = golang:1.27.5-bookworm@sha256:d545147393d9f53226bb60624f0f53a6173493c9d3eb456ec800e15b9152036e

all:
	docker run --rm --platform linux/amd64 -u $$(id -u):$$(id -g) -e HOME=/tmp -v "$(CURDIR)":/here -w /here $(CONTAINER) make programs

export GOOS = linux
export GOARCH = amd64
export CGO_ENABLED = 0
PROGRAMS = $(notdir $(patsubst %/main.go,%,$(wildcard projects/*/main.go projects/*/*/main.go)))

programs: build/agent build/preload.so $(addprefix build/,$(PROGRAMS))

build/agent: $(wildcard agent/*.go) go.mod
	go build -trimpath -buildvcs=false -ldflags '-s -w' -o $@ ./agent

build/preload.so: preload/preload.c
	@mkdir -p build
	$(CC) -O2 -Wall -shared -fPIC -o $@ $<

$(addprefix build/,$(PROGRAMS)): $(wildcard projects/*/*.go projects/*/*/*.go) go.mod
	go build -trimpath -buildvcs=false -ldflags '-s -w' -o $@ ./$(dir $(firstword $(wildcard projects/$(notdir $@)/main.go projects/*/$(notdir $@)/main.go)))

test:
	env -u GOOS -u GOARCH go vet ./... && env -u GOOS -u GOARCH go test ./...
	python3 -m pytest -q tests

clean:
	rm -rf build

.PHONY: all programs test clean
