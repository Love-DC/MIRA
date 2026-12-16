// Platform Check is a standalone fixture; it does not import the launcher.
package main

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

// Set by the fixture-only build helper. Versions share neither install files
// nor writable state with the launcher or any game.
var version = "dev"

const marker = "Frontier Hub standalone fixture state\n"
const markerName = "platform-check-fixture-v1.marker"

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string) error {
	banner := "Platform Check " + version
	switch {
	case len(args) == 0:
		return display(banner)
	case len(args) == 1 && args[0] == "--version":
		fmt.Println(banner)
		return nil
	case len(args) == 3 && args[0] == "--test-state":
		if err := testState(args[1], args[2]); err != nil {
			return err
		}
		fmt.Printf("%s: fixture state %s OK\n", banner, args[1])
		return nil
	default:
		return errors.New("usage: platform-check [--version | --test-state {write|read} ABSOLUTE_TEST_DIRECTORY]")
	}
}

func testState(action, root string) error {
	if !filepath.IsAbs(root) {
		return errors.New("test directory must be absolute")
	}
	dir, err := os.Lstat(root)
	if err != nil {
		return err
	}
	if !dir.IsDir() {
		return errors.New("test directory must be an existing directory, not a link")
	}
	path := filepath.Join(root, markerName)
	switch action {
	case "write":
		// Never replace or truncate a pre-existing marker (including a link).
		f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			return err
		}
		_, err = io.WriteString(f, marker)
		return errors.Join(err, f.Close())
	case "read":
		entry, err := os.Lstat(path)
		if err != nil {
			return err
		}
		if !entry.Mode().IsRegular() || entry.Size() != int64(len(marker)) {
			return errors.New("fixture marker is not a regular file of the expected size")
		}
		f, err := os.Open(path)
		if err != nil {
			return err
		}
		defer f.Close()
		data, err := io.ReadAll(io.LimitReader(f, int64(len(marker)+1)))
		if err != nil {
			return err
		}
		if !bytes.Equal(data, []byte(marker)) {
			return errors.New("fixture marker contents changed")
		}
		return nil
	default:
		return errors.New("unrecognized test-state operation")
	}
}
