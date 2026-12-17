extends RefCounted

## Template only: replace the observable behavior before reviewing for integration.
func visible_tiles(units: Array[Vector2i], bounds: Vector2i, _blocked: Dictionary = {}) -> Dictionary:
	var visible := {}
	var area := Rect2i(Vector2i.ZERO, bounds)
	for unit in units:
		if area.has_point(unit):
			visible[unit] = true
	return visible
