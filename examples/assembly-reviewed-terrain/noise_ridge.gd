# SPDX-License-Identifier: MIT
extends RefCounted
## terrain.cells v1. Godot's bundled FastNoiseLite is the only noise implementation.
const CHUNK_EDGE: int = 8
const SEED: int = 84172
var bounds := Vector2i(32, 24)
var blocked: Dictionary = {}
var spawns: Array[Vector2i] = [Vector2i(3, 4), Vector2i(5, 6)]

func _init() -> void:
	var noise := FastNoiseLite.new()
	noise.seed = SEED
	noise.noise_type = FastNoiseLite.TYPE_PERLIN
	noise.frequency = 0.11
	noise.fractal_type = FastNoiseLite.FRACTAL_NONE
	for y in bounds.y:
		for x in bounds.x:
			var tile := Vector2i(x, y)
			# A short spawn connection and the row-4 path are guaranteed walkable.
			if y == 4 or (x == 5 and y >= 4 and y <= 6):
				continue
			if noise.get_noise_2d(x, y) > 0.22:
				blocked[tile] = true

func chunk_of(tile: Vector2i) -> Vector2i:
	return Vector2i(floori(float(tile.x) / CHUNK_EDGE), floori(float(tile.y) / CHUNK_EDGE))

func build_chunk(chunk: Vector2i) -> Dictionary:
	var start := chunk * CHUNK_EDGE
	if chunk.x < 0 or chunk.y < 0 or start.x >= bounds.x or start.y >= bounds.y:
		return {}
	var finish := (start + Vector2i(CHUNK_EDGE, CHUNK_EDGE)).min(bounds)
	var result: Dictionary = {}
	for y in range(start.y, finish.y):
		for x in range(start.x, finish.x):
			var tile := Vector2i(x, y)
			result[tile] = blocked.has(tile)
	return result
