extends RefCounted
## Native Godot provider for the experiment's cardinal route contract.

func find_route(start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary) -> Array[Vector2i]:
	var empty: Array[Vector2i] = []
	var region := Rect2i(Vector2i.ZERO, bounds)
	if not region.has_point(start) or not region.has_point(goal) or blocked.has(start) or blocked.has(goal):
		return empty
	var grid := AStarGrid2D.new()
	grid.region = region
	grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_NEVER
	grid.update()
	for cell: Vector2i in blocked:
		if region.has_point(cell):
			grid.set_point_solid(cell)
	var steps := grid.get_id_path(start, goal)
	if not steps.is_empty():
		steps.pop_front()
	return steps
