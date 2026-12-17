extends RefCounted
## Tiny training objective for the known Canal Crossings map. No saved state.

const ZONE := Rect2i(24, 10, 3, 3)
const BEACON := Vector2i(25, 11)
const SCOUTS_REQUIRED := 2

static func occupied_tiles(cells: Array[Vector2i]) -> int:
	var occupied := {}
	for cell in cells:
		if ZONE.has_point(cell):
			occupied[cell] = true
	return occupied.size()

static func feedback(count: int) -> String:
	if count >= SCOUTS_REQUIRED:
		return "Relay complete: 2/2"
	return "At relay: %d/2" % count
