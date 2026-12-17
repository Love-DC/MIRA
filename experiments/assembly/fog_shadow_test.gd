extends SceneTree
## Runs the shipped scene with the requested composition, on its real map.

const SIMPLE = preload("res://fog_basic.gd")
const SHADOW = preload("res://fog_shadow.gd")
const RIDGE := Vector2i(15, 5)
const BEHIND := Vector2i(16, 5)
const FLANK := Vector2i(14, 3)

var checks := 0
var failures := 0


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var variant := OS.get_environment("MIRA_EXPECT_FOG")
	var expect_occluded := variant == "shadow"
	var expect_enabled := variant != "off"
	if variant not in ["shadow", "simple", "off"] or change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	for _frame in range(3):
		await process_frame
	var demo := current_scene
	if demo == null or demo.get("_orders") == null:
		printerr("scene failed to load providers")
		quit(1)
		return
	# Locate observers beside the real ridge in the test only; the fixture uses
	# fixed placements so we can compare the very same terrain across modes.
	var scouts: Array[Vector2i] = [Vector2i(14, 5), Vector2i(12, 4)]
	demo.get("_orders").call("reset", scouts)
	demo.call("_update_vision")
	var terrain: RefCounted = demo.get("_terrain")
	var bounds: Vector2i = terrain.get("bounds")
	var obstacles: Dictionary = terrain.get("blocked")
	var original := obstacles.duplicate()

	check(demo.call("fog_enabled") == expect_enabled, "expected composition activated")
	check(not demo.call("is_walkable", RIDGE) and demo.call("is_walkable", BEHIND), "real ridge and open tile behind")
	var seen: Dictionary = demo.get("_visible").duplicate()
	if expect_enabled:
		check(seen.has(RIDGE) and seen.has(FLANK), "ridge face and clear flank visible")
		check(seen.has(BEHIND) != expect_occluded, "behind-wall tile reflects selected provider")
		key_f(demo)
		check(not demo.call("fog_enabled") and demo.get("_visible").is_empty(), "F unmounts mask and does not replace terrain")
		key_f(demo)
		check(demo.call("fog_enabled") and demo.get("_visible") == seen,
			"F reattaches the original provider with the same view")
	else:
		check(seen.is_empty() and demo.get("_explored").is_empty(), "off does not apply any visibility filter")
	check(obstacles == original and demo.call("unit_cells") == scouts, "view changes leave world and positions unchanged")

	var simple := SIMPLE.new()
	var shadow := SHADOW.new()
	var edge: Array[Vector2i] = [Vector2i.ZERO, Vector2i(31, 23), Vector2i(14, 5), Vector2i(-1, 0)]
	check(shadow.visible_tiles(edge, bounds) == simple.visible_tiles(edge, bounds),
		"unobstructed radius and boundary match simple fog exactly")
	check(simple.visible_tiles(scouts, bounds, obstacles) == simple.visible_tiles(scouts, bounds),
		"simple provider ignores optional blocked input")
	var micros: Array[int] = []
	for provider in [simple, shadow]:
		var started := Time.get_ticks_usec()
		for _i in range(3000):
			provider.visible_tiles(scouts, bounds, obstacles)
		micros.append(Time.get_ticks_usec() - started)
	print("SHADOW_FIELD_BENCH visits=3000 simple_usec=%d shadow_usec=%d" % micros)
	print("SHADOW_FIELD_RESULT mode=%s passed=%d/%d" % [variant, checks - failures, checks])
	quit(failures)


func key_f(demo: Node) -> void:
	var event := InputEventKey.new()
	event.keycode = KEY_F
	event.pressed = true
	demo.call("_unhandled_input", event)


func check(value: bool, description: String) -> void:
	checks += 1
	if not value:
		failures += 1
		printerr(description)
