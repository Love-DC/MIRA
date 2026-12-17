# SPDX-License-Identifier: MIT
# Original GridSearch code copyright (c) 2020 Gabriele Gilardi.
# GDScript adaptation of GridSearch.bfs and GridSearch.get_path.
# See upstream/GridSearch.md and upstream/GridSearch-LICENSE.txt.
extends RefCounted

const OFFSETS: Array[Vector2i] = [Vector2i.RIGHT, Vector2i.DOWN, Vector2i.LEFT, Vector2i.UP]


## Find a minimum-step route in the supplied rectangle, excluding the start.
## Obstacle keys denote blocked tiles. Empty means unreachable or already there.
func find_route(
	start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary
) -> Array[Vector2i]:
	var area := Rect2i(Vector2i.ZERO, bounds)
	if not area.has_point(start) or not area.has_point(goal):
		return []
	if blocked.has(start) or blocked.has(goal):
		return []

	var queue: Array[Vector2i] = [start]
	var previous := {start: null}
	var head := 0
	while head < queue.size():
		var current: Vector2i = queue[head]
		head += 1
		if current == goal:
			return _get_path(previous, start, goal)
		for offset in OFFSETS:
			var neighbour: Vector2i = current + offset
			if area.has_point(neighbour) and not blocked.has(neighbour) and not previous.has(neighbour):
				queue.push_back(neighbour)
				previous[neighbour] = current
	return []


func _get_path(previous: Dictionary, start: Vector2i, goal: Vector2i) -> Array[Vector2i]:
	var current := goal
	var path: Array[Vector2i] = []
	while current != start:
		path.push_back(current)
		current = previous[current]
	path.reverse()
	return path
