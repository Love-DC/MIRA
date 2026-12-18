extends RefCounted
## A terrain.cells v1 provider for this reviewed scratch example, not shipped by MIRA.

const EDGE := 8
var bounds := Vector2i(32, 24)
var blocked: Dictionary = {}
var spawns: Array[Vector2i] = []

func _init() -> void:
	var board := FileAccess.get_file_as_string("res://authored-field.txt").split("\n", false)
	if board.size() != bounds.y:
		return
	var walls := {}
	var entrances := {}
	for y in range(bounds.y):
		var row: String = board[y]
		if row.length() != bounds.x:
			return
		for x in range(bounds.x):
			match row[x]:
				"#": walls[Vector2i(x, y)] = true
				"A", "B":
					if entrances.has(row[x]):
						return
					entrances[row[x]] = Vector2i(x, y)
				".":
					pass
				_:
					return
	if not entrances.has("A") or not entrances.has("B"):
		return
	blocked = walls
	spawns.append(entrances["A"])
	spawns.append(entrances["B"])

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
