extends SceneTree
## Real UI smoke in a rendered Godot process; diagnostic queries are read-only.
const EVIDENCE := "user://mira-assembly/verify-witness.json"
var demo: Node
var snapshot_path := ""
var checks := 0
var failures := 0

func _initialize() -> void:
	run.call_deferred()

func check(value: bool, description: String) -> bool:
	checks += 1
	if not value:
		failures += 1
	print("[MIRA_SMOKE_%s] %s" % ["PASS" if value else "FAIL", description])
	return value

func done() -> void:
	print("[MIRA_SMOKE_RESULT] passed=%d total=%d" % [checks - failures, checks])
	quit(0 if failures == 0 else 1)

func frames(count: int) -> void:
	for i in count:
		await process_frame

func click(at: Vector2, which: MouseButton = MOUSE_BUTTON_LEFT) -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = which
		event.position = at
		event.global_position = at
		event.pressed = down
		root.push_input(event, true)
		await process_frame

func key(code: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.physical_keycode = code
		event.pressed = down
		root.push_input(event, true)
		await process_frame

func wait_for(predicate: Callable, limit_ms: int = 12000) -> bool:
	var deadline := Time.get_ticks_msec() + limit_ms
	while Time.get_ticks_msec() < deadline:
		if predicate.call():
			return true
		await process_frame
	return false

func cell(tile: Vector2i) -> Vector2:
	return demo.call("tile_center", tile)

func drag_select() -> void:
	var top := cell(Vector2i(3,4)) - Vector2(10,10)
	var bottom := cell(Vector2i(5,6)) + Vector2(10,10)
	var press := InputEventMouseButton.new()
	press.position = top
	press.global_position = top
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	root.push_input(press, true)
	await process_frame
	for step in 5:
		var move := InputEventMouseMotion.new()
		move.position = top.lerp(bottom, (step + 1) / 5.0)
		move.global_position = move.position
		move.button_mask = MOUSE_BUTTON_MASK_LEFT
		root.push_input(move, true)
		await process_frame
	var release := InputEventMouseButton.new()
	release.position = bottom
	release.global_position = bottom
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	root.push_input(release, true)
	await process_frame

func encode(cells: Array) -> Array:
	var out: Array = []
	for p: Vector2i in cells:
		out.append([p.x, p.y])
	return out

func snap() -> Dictionary:
	return {"cells": encode(demo.call("unit_cells")), "fog": demo.call("fog_enabled"),
		"provider": demo.call("path_provider")}

func observed() -> String:
	return JSON.stringify(encode(demo.call("unit_cells")))

func shot(stage: String) -> void:
	var destination := OS.get_environment("MIRA_ASSEMBLY_EVIDENCE_DIR")
	if destination.is_empty():
		return
	await RenderingServer.frame_post_draw
	var result := root.get_texture().get_image().save_png(destination.path_join(stage + ".png"))
	check(result == OK, "rendered screenshot " + stage)

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var restart := args == PackedStringArray(["--mira-smoke-restart"])
	var profile := OS.get_environment("XDG_DATA_HOME").simplify_path()
	var data := ProjectSettings.globalize_path("user://").simplify_path()
	if OS.get_name() != "Linux" or DisplayServer.get_name() == "headless" 			or not profile.is_absolute_path() or not profile.get_file().begins_with("mira-smoke-") 			or not data.begins_with(profile + "/") 			or (not restart and args != PackedStringArray(["--mira-smoke-play"])) 			or FileAccess.file_exists(EVIDENCE) != restart:
		printerr("[MIRA_SMOKE_REFUSED] isolated rendered Linux profile required")
		quit(2)
		return
	if not check(change_scene_to_file("res://main.tscn") == OK, "load real assembly scene"):
		done()
		return
	await frames(8)
	demo = current_scene
	snapshot_path = str(demo.call("snapshot_path"))
	if not check(not snapshot_path.is_empty() and FileAccess.file_exists(snapshot_path) == restart, "startup composition owns the expected checkpoint"):
		done()
		return
	if restart:
		var active_provider := str(demo.call("path_provider"))
		var active_fog := bool(demo.call("fog_enabled"))
		check(active_provider == "grid_astar" and active_fog, "fresh process uses its startup composition before F9")
		var expected: Variant = JSON.parse_string(FileAccess.get_file_as_string(EVIDENCE))
		if not check(expected is Dictionary and int(expected.get("pid", 0)) != OS.get_process_id()
				and str(expected.get("sha", "")) == FileAccess.get_sha256(snapshot_path), "different process and exact save SHA"):
			done()
			return
		await key(KEY_F9)
		check(await wait_for(func(): return observed() == str(expected.get("observed", ""))),
			"F9 restores both exact saved cells in fresh process")
		check(str(demo.call("path_provider")) == active_provider and bool(demo.call("fog_enabled")) == active_fog,
			"reopen does not override composition selected for that process")
		await shot("04-restarted")
		done()
		return

	var initial: Array = demo.call("unit_cells")
	if not check(initial == [Vector2i(3,4), Vector2i(5,6)], "expected two initial units"):
		done()
		return
	await drag_select()
	if not check(demo.call("selected_count") == 2, "left drag selects both units"):
		done()
		return
	await shot("01-selected")
	var before_provider := str(demo.call("path_provider"))
	var default_only := OS.get_environment("MIRA_ASSEMBLY_DEFAULT_ONLY") == "1"
	if default_only:
		check(before_provider != "external" and not before_provider.is_empty(), "default provider is active")
	else:
		await key(KEY_P)
		if not check(str(demo.call("path_provider")) != before_provider and str(demo.call("path_provider")) == "external", "P selects external path provider"):
			done()
			return
	var fog_before := bool(demo.call("fog_enabled"))
	await key(KEY_F)
	check(fog_before and not bool(demo.call("fog_enabled")), "F switches fog OFF")
	var target := Vector2i(18,5)
	var tx := OS.get_environment("MIRA_ASSEMBLY_TARGET_X")
	var ty := OS.get_environment("MIRA_ASSEMBLY_TARGET_Y")
	if tx.is_valid_int() and ty.is_valid_int():
		target = Vector2i(int(tx), int(ty))
	var start_ms := Time.get_ticks_msec()
	await click(cell(target), MOUSE_BUTTON_RIGHT)
	var visited: Array = []
	var moving := true
	while moving and Time.get_ticks_msec() - start_ms < 14500:
		var current: Array = demo.call("unit_cells")
		if visited.is_empty() or visited.back() != current:
			visited.append(current.duplicate())
		moving = not (current.size() == 2 and current[0].distance_to(target) <= 2
			and current[1].distance_to(target) <= 2 and current[0] != current[1])
		await process_frame
	var elapsed := Time.get_ticks_msec() - start_ms
	print("[MIRA_SMOKE_MOVE] target=", target, " elapsed_ms=", elapsed, " visited=", visited)
	if not check(not moving and visited.size() > 2, "selected provider moves both units to target vicinity with fog OFF"):
		done()
		return
	var bypassed: Dictionary = {}
	var traversed_blocked := false
	for pair: Array in visited:
		for i in pair.size():
			var tile: Vector2i = pair[i]
			if not bool(demo.call("is_walkable", tile)):
				traversed_blocked = true
			if tile.x == 15 and tile.y in [7,8,16,17]:
				bypassed[i] = true
	check(not bool(demo.call("is_walkable", Vector2i(15,5))) and bypassed.size() == 2
		and not traversed_blocked, "both actors cross the ridge by a real passage, not a wall")
	await create_timer(0.6).timeout
	await shot("02-provider-fog-off")
	await key(KEY_F5)
	if not check(await wait_for(func(): return FileAccess.file_exists(snapshot_path)), "F5 creates isolated save"):
		done()
		return
	var saved: Variant = JSON.parse_string(FileAccess.get_file_as_string(snapshot_path))
	if not check(saved is Dictionary, "F5 wrote JSON object"):
		done()
		return
	var witness := FileAccess.open(EVIDENCE, FileAccess.WRITE)
	if not check(witness != null, "write test-only witness"):
		done()
		return
	var expectation := observed()
	var sha := FileAccess.get_sha256(snapshot_path)
	witness.store_string(JSON.stringify({"pid": OS.get_process_id(), "sha": sha, "observed": expectation}))
	witness.close()
	var old_fog := bool(demo.call("fog_enabled"))
	var old_provider := str(demo.call("path_provider"))
	await click(cell(Vector2i(24,12)), MOUSE_BUTTON_RIGHT)
	check(await wait_for(func(): return observed() != expectation), "second right-click moves units away from saved positions")
	await key(KEY_F9)
	check(await wait_for(func(): return observed() == expectation)
		and FileAccess.get_sha256(snapshot_path) == sha, "F9 restores positions without rewriting save")
	check(bool(demo.call("fog_enabled")) == old_fog and str(demo.call("path_provider")) == old_provider,
		"F9 does not change runtime provider composition")
	await shot("03-local-reload")
	done()
