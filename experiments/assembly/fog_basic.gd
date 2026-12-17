extends RefCounted

## A small circular view for the assembly demo. No exploration memory:
## this module returns only the union of currently visible cells.
const VIEW_RADIUS: int = 3

func visible_tiles(units: Array[Vector2i], bounds: Vector2i, _blocked: Dictionary = {}) -> Dictionary:
	var visible := {}
	for unit in units:
		if not _inside(unit, bounds):
			continue
		for dy in range(-VIEW_RADIUS, VIEW_RADIUS + 1):
			for dx in range(-VIEW_RADIUS, VIEW_RADIUS + 1):
				if dx * dx + dy * dy > VIEW_RADIUS * VIEW_RADIUS:
					continue
				var tile := unit + Vector2i(dx, dy)
				if _inside(tile, bounds):
					visible[tile] = true
	return visible

func _inside(tile: Vector2i, bounds: Vector2i) -> bool:
	return tile.x >= 0 and tile.y >= 0 and tile.x < bounds.x and tile.y < bounds.y
