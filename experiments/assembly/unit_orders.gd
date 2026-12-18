extends RefCounted
## Owns integer positions, selected units and queued moves. No renderer or disk.

const MAX_QUEUED_STEPS := 2048

var cells: Array[Vector2i] = []
var selected: Array[int] = []
var queues: Dictionary = {}

func reset(positions: Array[Vector2i]) -> void:
	cells = positions.duplicate()
	selected.clear()
	queues.clear()

func select_pixels(area: Rect2, click_cell: Vector2i, center: Callable, shift := false) -> void:
	if not shift:
		selected.clear()
	var click := area.size.length_squared() < 16.0
	for i in range(cells.size()):
		if (click and cells[i] == click_cell) or (not click and area.has_point(center.call(cells[i]))):
			if shift and click and selected.has(i):
				selected.erase(i)
			elif not selected.has(i):
				selected.append(i)

func cycle_owned_scout(backwards := false) -> int:
	# This provider owns the player's scouts only; do not inspect terrain,
	# visibility or any external actors to decide which scouts to cycle.
	if cells.is_empty():
		return -1
	var next := cells.size() - 1 if backwards else 0
	if selected.size() == 1:
		next = posmod(selected[0] + (-1 if backwards else 1), cells.size())
	selected.clear()
	selected.append(next)
	return next

func order(goal: Vector2i, route: Callable, walkable: Callable, queued := false) -> int:
	var assigned := {}
	var count := 0
	for i in selected:
		var pending: Array = queues.get(i, []) if queued else []
		var start: Vector2i = pending.back() if not pending.is_empty() else cells[i]
		# Replace a unit's current order only when a new route is accepted.
		# The target is first pick; squad partners take nearby free cells.
		for offset in [Vector2i.ZERO, Vector2i.DOWN, Vector2i.RIGHT, Vector2i.UP,
				Vector2i.LEFT, Vector2i(1, 1), Vector2i(-1, 1), Vector2i(0, 2)]:
			var end: Vector2i = goal + offset
			if assigned.has(end) or not walkable.call(end):
				continue
			if cells.has(end) and cells[i] != end:
				continue
			var steps: Array = route.call(start, end)
			if steps.is_empty() and start != end:
				continue
			if queued and pending.size() + steps.size() > MAX_QUEUED_STEPS:
				continue
			assigned[end] = true
			if queued:
				pending.append_array(steps)
				queues[i] = pending
			else:
				queues[i] = steps.duplicate()
			count += 1
			break
	return count

func pending_step_counts(explored: Dictionary, reveal_all: bool) -> PackedInt32Array:
	var counts := PackedInt32Array()
	for i in range(cells.size()):
		var route: Array = queues.get(i, [])
		var amount := route.size()
		if not reveal_all:
			for tile: Vector2i in route:
				if not explored.has(tile):
					amount = -1 # Do not disclose exact length across unexplored cells.
					break
		counts.append(amount)
	return counts

func stop_selected() -> int:
	var stopped := 0
	for i in selected:
		var pending: Array = queues.get(i, [])
		if not pending.is_empty():
			queues.erase(i)
			stopped += 1
	return stopped

func step() -> bool:
	var moved := false
	for i in queues.keys():
		var route: Array = queues[i]
		if route.is_empty():
			queues.erase(i)
			continue
		cells[i] = route.pop_front()
		if route.is_empty():
			queues.erase(i)
		moved = true
	return moved
