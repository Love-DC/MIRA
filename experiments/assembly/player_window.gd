extends Node
## A display-only shortcut. It neither owns game input nor persists machine settings.

var _return_mode: Window.Mode = Window.MODE_WINDOWED

func _unhandled_key_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.ctrl_pressed or key.meta_pressed or key.shift_pressed:
		return
	var f11 := key.keycode == KEY_F11 and not key.alt_pressed
	var alt_enter := key.alt_pressed and key.keycode in [KEY_ENTER, KEY_KP_ENTER]
	if not f11 and not alt_enter:
		return
	if alt_enter:
		var focus := get_viewport().gui_get_focus_owner()
		if focus is LineEdit or focus is TextEdit:
			return
	var window := get_window()
	match window.mode:
		Window.MODE_WINDOWED, Window.MODE_MAXIMIZED:
			_return_mode = window.mode
			window.mode = Window.MODE_FULLSCREEN
		Window.MODE_FULLSCREEN, Window.MODE_EXCLUSIVE_FULLSCREEN:
			window.mode = _return_mode
		_:
			return
	get_viewport().set_input_as_handled()
