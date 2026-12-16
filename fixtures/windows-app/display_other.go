//go:build !windows

package main

import "fmt"

func display(banner string) error {
	_, err := fmt.Printf("%s\nStandalone fixture opened. No launcher or game is required.\n", banner)
	return err
}
