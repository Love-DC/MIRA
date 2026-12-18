# SPDX-License-Identifier: MIT
extends RefCounted

## Independent contract example, not a shipped provider. A bounded monotone
## relaxation builds a distance field backwards from the goal; following
## decreasing distances returns a deterministic shortest route on the demo grid.
const LIMIT: int = 1024
const OFFSETS: Array[Vector2i] = [Vector2i.UP, Vector2i.RIGHT, Vector2i.DOWN, Vector2i.LEFT]

func find_route(start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary) -> Array[Vector2i]:
	var empty: Array[Vector2i] = []
	if bounds.x <= 0 or bounds.y <= 0 or bounds.x > LIMIT or bounds.y > LIMIT:
		return empty
	var total: int = bounds.x * bounds.y
	if total > LIMIT:
		return empty
	var area := Rect2i(Vector2i.ZERO, bounds)
	if start == goal or not area.has_point(start) or not area.has_point(goal) or blocked.has(start) or blocked.has(goal):
		return empty
	var distances := PackedInt32Array()
	distances.resize(total)
	distances.fill(total)
	distances[goal.y * bounds.x + goal.x] = 0
	for sweep in total:
		var changed: bool = false
		for y in bounds.y:
			for x in bounds.x:
				var tile := Vector2i(x, y)
				if blocked.has(tile):
					continue
				var index: int = y * bounds.x + x
				for offset: Vector2i in OFFSETS:
					var neighbor: Vector2i = tile + offset
					if not area.has_point(neighbor):
						continue
					var candidate: int = distances[neighbor.y * bounds.x + neighbor.x] + 1
					if candidate < distances[index]:
						distances[index] = candidate
						changed = true
		if not changed:
			break
	var remaining: int = distances[start.y * bounds.x + start.x]
	if remaining == total:
		return empty
	var current: Vector2i = start
	var result: Array[Vector2i] = []
	while remaining > 0:
		var moved: bool = false
		for offset: Vector2i in OFFSETS:
			var next: Vector2i = current + offset
			if area.has_point(next) and distances[next.y * bounds.x + next.x] == remaining - 1:
				result.append(next)
				current = next
				remaining -= 1
				moved = true
				break
		if not moved:
			return empty
	return result
