extends RefCounted
## Fixed geometry for one transient authored Player session. No files/resources are loaded.

const EDGE := 8
var bounds := Vector2i(32, 24)
var blocked: Dictionary = {}
var spawns: Array[Vector2i] = []

func configure(data: String) -> bool:
	if data.length() != bounds.x * bounds.y:
		return false
	var walls := {}
	var entrances := {}
	for y in range(bounds.y):
		for x in range(bounds.x):
			var cell := data[y * bounds.x + x]
			match cell:
				"#": walls[Vector2i(x, y)] = true
				"A", "B":
					if entrances.has(cell):
						return false
					entrances[cell] = Vector2i(x, y)
				".":
					pass
				_:
					return false
	if not entrances.has("A") or not entrances.has("B"):
		return false
	blocked = walls
	spawns.append(entrances["A"])
	spawns.append(entrances["B"])
	return true

func chunk_of(tile: Vector2i) -> Vector2i:
	return Vector2i(floori(float(tile.x) / EDGE), floori(float(tile.y) / EDGE))

func build_chunk(chunk: Vector2i) -> Dictionary:
	var tiles := {}
	var start := chunk * EDGE
	var finish := (start + Vector2i(EDGE, EDGE)).min(bounds)
	if start.x < 0 or start.y < 0 or start.x >= bounds.x or start.y >= bounds.y:
		return tiles
	for y in range(start.y, finish.y):
		for x in range(start.x, finish.x):
			var tile := Vector2i(x, y)
			tiles[tile] = blocked.has(tile)
	return tiles
