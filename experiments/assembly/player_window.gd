extends Node
## A display-only shortcut. It neither owns game input nor persists machine settings.

var _return_mode: Window.Mode = Window.MODE_WINDOWED

func _unhandled_key_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.keycode != KEY_F11 \
			or key.ctrl_pressed or key.alt_pressed or key.meta_pressed or key.shift_pressed:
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
