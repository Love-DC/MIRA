extends RefCounted

## Coordinates are world tiles. The origin is (0, 0) and bounds are exclusive.
const CHUNK_EDGE: int = 8

var bounds := Vector2i(32, 24)
var blocked: Dictionary = {}
var spawns: Array[Vector2i] = [Vector2i(3, 4), Vector2i(5, 6)]


func _init() -> void:
	# A ridge with two passages makes routing and sight changes visible.
	for y in range(2, 22):
		if y not in [7, 8, 16, 17]:
			blocked[Vector2i(15, y)] = true
	# Distinct shapes on each side are landmarks, not impassable areas.
	_mark_rect(Rect2i(8, 11, 4, 3))
	_mark_rect(Rect2i(21, 4, 3, 4))
	_mark_rect(Rect2i(26, 15, 3, 3))


func _mark_rect(rect: Rect2i) -> void:
	for y in range(rect.position.y, rect.end.y):
		for x in range(rect.position.x, rect.end.x):
			blocked[Vector2i(x, y)] = true


func chunk_of(tile: Vector2i) -> Vector2i:
	return Vector2i(floori(float(tile.x) / CHUNK_EDGE), floori(float(tile.y) / CHUNK_EDGE))


## Maps every in-bounds tile of this chunk to its blocked flag.
## Out-of-map chunks return an empty dictionary.
func build_chunk(chunk: Vector2i) -> Dictionary:
	var result: Dictionary = {}
	if chunk.x < 0 or chunk.y < 0 or chunk.x > (bounds.x - 1) / float(CHUNK_EDGE) \
			or chunk.y > (bounds.y - 1) / float(CHUNK_EDGE):
		return result
	var start := chunk * CHUNK_EDGE
	var finish := (start + Vector2i(CHUNK_EDGE, CHUNK_EDGE)).min(bounds)
	for y in range(start.y, finish.y):
		for x in range(start.x, finish.x):
			var tile := Vector2i(x, y)
			result[tile] = blocked.has(tile)
	return result
