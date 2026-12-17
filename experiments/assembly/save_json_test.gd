extends SceneTree

const Save = preload("res://experiments/assembly/save_json.gd")
const SLOT := "user://mira-assembly/demo.json"
var passed := 0
var total := 0

func check(ok: bool, label: String) -> void:
	total += 1
	if ok:
		passed += 1
	else:
		printerr("FAIL save: ", label)

func _initialize() -> void:
	# This script intentionally creates invalid fixtures. Never run it in the
	# product profile or an existing save folder.
	var home := OS.get_environment("XDG_DATA_HOME").simplify_path()
	var actual := ProjectSettings.globalize_path("user://").simplify_path()
	if not home.get_file().begins_with("mira-assembly-save-test.") or not actual.begins_with(home + "/") \
			or DirAccess.dir_exists_absolute("user://mira-assembly"):
		push_error("Use a fresh disposable mira-assembly-save-test profile.")
		quit(2)
		return
	var save := Save.new()
	var opening: Array[Vector2i] = [Vector2i(3,4), Vector2i(5,6)]
	var moved: Array[Vector2i] = [Vector2i(25,19), Vector2i(-2147483648,2147483647)]
	check(not save.read_snapshot(SLOT).ok, "missing file")
	check(save.write_snapshot(SLOT, opening) == OK, "write fresh snapshot")
	var first := save.read_snapshot(SLOT)
	check(first.ok and first.positions == opening, "positions round trip in order")
	check(save.write_snapshot(SLOT, moved) == OK and save.read_snapshot(SLOT).get("positions") == moved, "replace and preserve exact integer coordinates")
	var initial_hash := FileAccess.get_sha256(SLOT)
	var too_many: Array[Vector2i] = []
	too_many.resize(Save.MAX_POSITIONS + 1)
	check(save.write_snapshot(SLOT, too_many) != OK and FileAccess.get_sha256(SLOT) == initial_hash,
		"invalid write refuses without changing the original")
	check(save.write_snapshot("user://mira-assembly/../not-a-demo-file.json", opening) != OK \
			and not FileAccess.file_exists("user://not-a-demo-file.json"), "escape from save folder refused")
	check(save.write_snapshot("user://other.json", opening) != OK and not save.read_snapshot("user://other.json").ok,
		"arbitrary paths refused")
	var bad_cases := [
		"{",
		'{"schema":2,"positions":[[3,4]]}',
		'{"schema":1,"positions":[[3.5,4]]}',
		'{"schema":1,"positions":[[3,2147483648]]}',
		'{"schema":1,"positions":[[true,4]]}',
		'{"schema":1,"positions":[[3,4],[5]]}',
		'{"schema":1,"positions":[],"extra":1}',
	]
	for i in bad_cases.size():
		var path := "user://mira-assembly/bad_%d.json" % i
		var fixture := FileAccess.open(path, FileAccess.WRITE)
		fixture.store_string(bad_cases[i])
		fixture.close()
		var raw_hash := FileAccess.get_sha256(path)
		check(not save.read_snapshot(path).ok and FileAccess.get_sha256(path) == raw_hash,
			"reject invalid bytes without rewriting them: case %d" % i)
	check(FileAccess.get_sha256(SLOT) == initial_hash, "invalid reads do not alter the valid snapshot")
	var folder := DirAccess.open("user://mira-assembly")
	var lines := folder.get_files()
	var no_temporary := true
	for name in lines:
		no_temporary = no_temporary and not name.contains(".tmp-")
	check(no_temporary, "no temporary file left after successful replacement or invalid input")
	print("MIRA JSON %d/%d" % [passed, total])
	quit(0 if passed == total else 1)
