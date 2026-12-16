package main

import (
	"syscall"
	"unsafe"
)

func display(banner string) error {
	title := syscall.StringToUTF16Ptr(banner)
	body := syscall.StringToUTF16Ptr("独立测试应用已运行。不依赖游戏平台，不会修改玩家存档。")
	proc := syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
	if err := proc.Find(); err != nil {
		return err
	}
	result, _, err := proc.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x40)
	if result == 0 {
		return err
	}
	return nil
}
