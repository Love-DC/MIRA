# SPDX-License-Identifier: CC0-1.0
# GDScript adaptation of Albert Ford's symmetric-shadowcasting (see upstream/SymmetricShadowcasting.md).
extends RefCounted


const VIEW_RADIUS := 3


## Current tiles only; the composition root owns remembered exploration.
func visible_tiles(units: Array[Vector2i], bounds: Vector2i, blocked: Dictionary = {}) -> Dictionary:
	var area := Rect2i(Vector2i.ZERO, bounds)
	var visible := {}
	for unit in units:
		if not area.has_point(unit):
			continue
		visible[unit] = true
		for cardinal in [Vector2i.UP, Vector2i.RIGHT, Vector2i.DOWN, Vector2i.LEFT]:
			_scan_quadrant(unit, cardinal, area, blocked, VIEW_RADIUS, visible)
	return visible


func _scan_quadrant(
	origin: Vector2i, cardinal: Vector2i, area: Rect2i,
	opaque: Dictionary, radius: int, visible: Dictionary
) -> void:
	# Each queued row holds depth and rational start/end slope.
	var rows: Array[Array] = [[1, Vector2i(-1, 1), Vector2i(1, 1)]]
	var tangent := Vector2i(absi(cardinal.y), absi(cardinal.x))
	while not rows.is_empty():
		var row: Array = rows.pop_back()
		var depth: int = row[0]
		if depth > radius:
			continue
		var lo: Vector2i = row[1]
		var hi: Vector2i = row[2]
		# Same tie handling as upstream: minimum rounds half up, maximum half down.
		var first := floori(float(2 * depth * lo.x + lo.y) / float(2 * lo.y))
		var last := ceili(float(2 * depth * hi.x - hi.y) / float(2 * hi.y))
		var previous_was_wall: Variant = null
		for col in range(first, last + 1):
			var tile := origin + cardinal * depth + tangent * col
			var inside := area.has_point(tile)
			var wall := not inside or opaque.has(tile)
			var symmetric := col * lo.y >= depth * lo.x and col * hi.y <= depth * hi.x
			if inside and depth * depth + col * col <= radius * radius and (wall or symmetric):
				visible[tile] = true
			var tile_slope := Vector2i(2 * col - 1, 2 * depth)
			if previous_was_wall == true and not wall:
				lo = tile_slope
			if previous_was_wall == false and wall:
				rows.append([depth + 1, lo, tile_slope])
			previous_was_wall = wall
		if previous_was_wall == false:
			rows.append([depth + 1, lo, hi])
