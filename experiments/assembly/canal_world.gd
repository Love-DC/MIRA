extends "res://grid_world.gd"
## Assembly terrain.cells v1: a fixed map with two staggered, one-tile gates.
## Reuses the bounds, starting tiles and chunk API, not the default map layout.

func _init() -> void:
	blocked.clear()
	for y in range(bounds.y):
		if y != 5:
			blocked[Vector2i(10, y)] = true
		if y != 17:
			blocked[Vector2i(20, y)] = true
	_mark_rect(Rect2i(5, 16, 3, 3))
	_mark_rect(Rect2i(25, 5, 3, 4))
