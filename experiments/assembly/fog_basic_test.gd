extends SceneTree

const Fog = preload("res://experiments/assembly/fog_basic.gd")
var passed := 0
var total := 0

func check(ok: bool, label: String) -> void:
	total += 1
	if ok:
		passed += 1
	else:
		printerr("FAIL fog: ", label)

func _initialize() -> void:
	var fog := Fog.new()
	var bounds := Vector2i(32, 24)
	var center := Vector2i(12, 12)
	var tiles := fog.visible_tiles([center], bounds)
	check(tiles.size() == 29 and tiles.has(center), "radius-three circular stencil")
	var symmetric := true
	for tile: Vector2i in tiles:
		var offset := tile - center
		symmetric = symmetric and tiles.has(center - offset)
		symmetric = symmetric and tiles.has(center + Vector2i(offset.y, offset.x))
	check(symmetric, "mirror and diagonal symmetry")
	check(tiles.has(center + Vector2i(3, 0)) and not tiles.has(center + Vector2i(3, 1)), "circular boundary")
	var edge := fog.visible_tiles([Vector2i.ZERO, Vector2i(-1, 2), Vector2i(32, 20)], bounds)
	check(edge.size() == 11 and not edge.has(Vector2i(-1, 0)), "edge clipping and outside unit ignored")
	var combined := fog.visible_tiles([center, Vector2i(3, 4), center], bounds)
	check(combined.size() == 58 and combined.has(Vector2i(3, 4)), "union with duplicate removed")
	check(fog.visible_tiles([], bounds).is_empty(), "empty unit list")
	check(fog.visible_tiles([center], Vector2i(0, 0)).is_empty(), "empty board")
	print("MIRA fog %d/%d" % [passed, total])
	quit(0 if passed == total else 1)
