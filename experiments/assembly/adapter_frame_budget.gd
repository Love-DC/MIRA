extends SceneTree
## Compare command batches on real headless Godot process frames.

const MAP = preload("res://grid_world.gd")
const ROUTE = preload("res://path_external.gd")
const FPS := 60
const PER_FRAME := 8
const REPETITIONS := 7

var terrain: RefCounted = MAP.new()
var route: RefCounted = ROUTE.new()


func _initialize() -> void:
	call_deferred("run_probe")


func run_probe() -> void:
	Engine.max_fps = FPS
	print("MIRA_ASSEMBLY_FRAME_PROBE godot=%s fps_cap=%d trials=%d units=2,64" %
		[Engine.get_version_info()["string"], FPS, REPETITIONS])
	var bounds: Vector2i = terrain.bounds
	var blocked: Dictionary = terrain.blocked.duplicate()
	blocked.make_read_only()
	var starts: Array[Vector2i] = []
	var goals: Array[Vector2i] = []
	for y in range(3, 11):
		for x in range(14, 6, -1):
			starts.append(Vector2i(x, y))
			goals.append(Vector2i(bounds.x - 1, 1 + posmod(y * 3 + x, bounds.y - 2)))

	var idle: Array[int] = []
	await process_frame
	var previous := Time.get_ticks_usec()
	for sample in range(30):
		await process_frame
		var now := Time.get_ticks_usec()
		idle.append(now - previous)
		previous = now
	print("idle interval_p50_us=%d interval_max_us=%d" % [median(idle), idle.max()])

	for units in [2, 64]:
		var start_batch := starts.slice(0, units)
		var goal_batch := goals.slice(0, units)
		var warmup_a: Dictionary = await perform(start_batch, goal_batch, bounds, blocked, units)
		var warmup_b: Dictionary = await perform(start_batch, goal_batch, bounds, blocked, PER_FRAME)
		if not equivalent(warmup_a, warmup_b, goal_batch):
			printerr("Warm-up produced unequal or incomplete routes.")
			quit(1)
			return

		var immediate: Array[Dictionary] = []
		var budgeted: Array[Dictionary] = []
		for trial in range(REPETITIONS):
			var unlimited: Dictionary
			var budget: Dictionary
			if trial % 2 == 0:
				unlimited = await perform(start_batch, goal_batch, bounds, blocked, units)
				budget = await perform(start_batch, goal_batch, bounds, blocked, PER_FRAME)
			else:
				budget = await perform(start_batch, goal_batch, bounds, blocked, PER_FRAME)
				unlimited = await perform(start_batch, goal_batch, bounds, blocked, units)
			if not equivalent(unlimited, budget, goal_batch):
				printerr("Trial produced unequal or incomplete routes.")
				quit(1)
				return
			immediate.append(unlimited)
			budgeted.append(budget)
		summarize("immediate", units, immediate)
		summarize("budget_8", units, budgeted)
	print("MIRA_ASSEMBLY_FRAME_PROBE route_outputs_equal=true")
	quit(0)


func perform(starts: Array[Vector2i], goals: Array[Vector2i], bounds: Vector2i,
		blocked: Dictionary, budget: int) -> Dictionary:
	# Start each policy on a new frame, separated by an idle frame.
	await process_frame
	await process_frame
	var began := Time.get_ticks_usec()
	var frame_start := began
	var maximum_interval := 0
	var maximum_query_work := 0
	var completed := 0
	var command_frames := 0
	var paths: Array[Array] = []
	while completed < starts.size():
		var until := mini(completed + budget, starts.size())
		var work_start := Time.get_ticks_usec()
		while completed < until:
			paths.append(route.find_route(starts[completed], goals[completed], bounds, blocked))
			completed += 1
		var now := Time.get_ticks_usec()
		maximum_query_work = maxi(maximum_query_work, now - work_start)
		command_frames += 1
		# Observe the next actual interval even following the last work frame.
		await process_frame
		var next := Time.get_ticks_usec()
		maximum_interval = maxi(maximum_interval, next - frame_start)
		frame_start = next
		if completed == starts.size():
			return {"maximum_interval": maximum_interval, "maximum_query_work": maximum_query_work,
				"completion": now - began, "command_frames": command_frames, "paths": paths}
	return {}


func equivalent(immediate: Dictionary, budgeted: Dictionary, goals: Array[Vector2i]) -> bool:
	var paths: Array = immediate["paths"]
	if paths != budgeted["paths"] or paths.size() != goals.size():
		return false
	for index in range(paths.size()):
		if paths[index].is_empty() or paths[index].back() != goals[index]:
			return false
	return true


func median(samples: Array[int]) -> int:
	var values := samples.duplicate()
	values.sort()
	return values[ceili(0.5 * values.size()) - 1]


func summarize(policy: String, units: int, trials: Array[Dictionary]) -> void:
	var maxima: Array[int] = []
	var work: Array[int] = []
	var completion: Array[int] = []
	for trial in trials:
		maxima.append(trial["maximum_interval"])
		work.append(trial["maximum_query_work"])
		completion.append(trial["completion"])
	print("policy=%s units=%d work_frames=%d trial_max_frame_p50_us=%d worst_frame_us=%d " %
		[policy, units, trials[0]["command_frames"], median(maxima), maxima.max()]
		+ "query_work_max_us=%d completion_p50_us=%d completion_max_us=%d" %
		[work.max(), median(completion), completion.max()])
