extends RefCounted
## Example wiring for Assembly v1. Not loaded by the game.
## Dense terrain chunks store false for open tiles. Adapters interpret key
## presence as blocked, so do not forward a dense chunk directly.
static func blocked_cells(chunk_flags: Dictionary) -> Dictionary:
	var blocked := {}
	for cell: Vector2i in chunk_flags:
		if chunk_flags[cell] == true:
			blocked[cell] = true
	return blocked
