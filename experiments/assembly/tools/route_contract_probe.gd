# SPDX-License-Identifier: MIT
extends RefCounted
## Deterministic contract cases for a local, already reviewed routes.cardinal provider.

class TopDetour:
	extends RefCounted
	func find_route(start: Vector2i, goal: Vector2i, _bounds: Vector2i, _blocked: Dictionary) -> Array[Vector2i]:
		return [start + Vector2i.UP, Vector2i(1, 0), goal + Vector2i.UP, goal]

class BottomDetour:
	extends RefCounted
	func find_route(start: Vector2i, goal: Vector2i, _bounds: Vector2i, _blocked: Dictionary) -> Array[Vector2i]:
		return [start + Vector2i.DOWN, Vector2i(1, 2), goal + Vector2i.DOWN, goal]

class IgnoresFalseKeys:
	extends TopDetour
	func find_route(start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary) -> Array[Vector2i]:
		if blocked.get(Vector2i(1, 1)) is bool and not blocked[Vector2i(1, 1)]:
			return [Vector2i(1, 1), goal]
		return super.find_route(start, goal, bounds, blocked)

class ChangesCallerInput:
	extends TopDetour
	func find_route(start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary) -> Array[Vector2i]:
		var route := super.find_route(start, goal, bounds, blocked)
		blocked[start] = true
		return route

static func run(provider: Object) -> Dictionary:
	var false_result := _case(provider, false)
	var null_result := _case(provider, null)
	return {
		"false_key": false_result["path"],
		"null_key": null_result["path"],
		"input_unchanged": false_result["unchanged"] and null_result["unchanged"],
	}

static func witness() -> Dictionary:
	var top := run(TopDetour.new())
	var bottom := run(BottomDetour.new())
	var ignores_false := run(IgnoresFalseKeys.new())
	var mutates := run(ChangesCallerInput.new())
	return {
		"ties_accepted": top["false_key"] and top["null_key"] and bottom["false_key"] and bottom["null_key"],
		"false_bypass_caught": not ignores_false["false_key"] and ignores_false["null_key"],
		"mutation_caught": mutates["false_key"] and mutates["null_key"] and not mutates["input_unchanged"],
	}

static func _case(provider: Object, obstacle_value: Variant) -> Dictionary:
	var start := Vector2i(0, 1)
	var goal := Vector2i(2, 1)
	var bounds := Vector2i(3, 3)
	var blocked := {Vector2i(1, 1): obstacle_value}
	var original := blocked.duplicate()
	var output: Variant = provider.call("find_route", start, goal, bounds, blocked)
	return {
		"path": _valid_shortest_detour(output, start, goal, bounds, original),
		"unchanged": blocked == original,
	}

static func _valid_shortest_detour(route: Variant, start: Vector2i, goal: Vector2i, bounds: Vector2i,
		original: Dictionary) -> bool:
	# The center wall forces a four-step detour; either side is equally short.
	if not route is Array or route.size() != 4 or route.back() != goal:
		return false
	var previous := start
	for tile: Variant in route:
		if not tile is Vector2i:
			return false
		var delta: Vector2i = (tile - previous).abs()
		if delta.x + delta.y != 1 or tile.x < 0 or tile.y < 0 or tile.x >= bounds.x \
				or tile.y >= bounds.y or original.has(tile):
			return false
		previous = tile
	return true
