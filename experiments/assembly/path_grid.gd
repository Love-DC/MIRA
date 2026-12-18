extends RefCounted
## Native Godot provider for the experiment's cardinal route contract.

var _grid: AStarGrid2D
var _region := Rect2i()
var _blocked: Dictionary = {}

func find_route(start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary) -> Array[Vector2i]:
	var empty: Array[Vector2i] = []
	var region := Rect2i(Vector2i.ZERO, bounds)
	if not region.has_point(start) or not region.has_point(goal) or blocked.has(start) or blocked.has(goal):
		return empty
	# The copied dictionary detects in-place edits to the caller's topology.
	# Compare blockers directly; do not serialize or rebuild a pixel-wide grid
	# for each new route query on the same map.
	if _grid == null or _region != region or _blocked != blocked:
		_build_grid(region, blocked)
	var steps := _grid.get_id_path(start, goal)
	if not steps.is_empty():
		steps.pop_front()
	return steps

func _build_grid(region: Rect2i, blocked: Dictionary) -> void:
	_region = region
	_blocked = blocked.duplicate()
	_grid = AStarGrid2D.new()
	_grid.region = region
	_grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_NEVER
	_grid.update()
	for cell: Vector2i in _blocked:
		if region.has_point(cell):
			_grid.set_point_solid(cell)
