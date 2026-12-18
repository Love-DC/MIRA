extends RefCounted

## Schema 1 stores ordered unit coordinates only. The caller owns grid,
## collision and unit-count rules. The demo never writes outside its save folder.
const SAVE_DIR: String = "user://mira-assembly"
const SCHEMA: int = 1
const MAX_POSITIONS: int = 1024
const MAX_BYTES: int = 128 * 1024
const BACKUP_SUFFIX := ".previous"

func write_snapshot(path: String, positions: Array[Vector2i]) -> Error:
	if not _valid_path(path) or positions.size() > MAX_POSITIONS:
		return ERR_INVALID_PARAMETER
	var result := DirAccess.make_dir_recursive_absolute(SAVE_DIR)
	if result != OK:
		return result
	var folder := DirAccess.open(SAVE_DIR)
	if folder == null:
		return DirAccess.get_open_error()
	if folder.is_link(path.get_file()) or DirAccess.dir_exists_absolute(path):
		return ERR_INVALID_PARAMETER

	# Keep exactly one previous valid snapshot in this slot. A broken current
	# file must never displace the last known good previous copy.
	var prior := _read_file(path, folder)
	if prior.get("ok", false):
		var previous: Array[Vector2i] = prior["positions"]
		result = _atomic_write(path + BACKUP_SUFFIX, _snapshot_json(previous), folder)
		if result != OK:
			return result
	return _atomic_write(path, _snapshot_json(positions), folder)

func _snapshot_json(positions: Array[Vector2i]) -> String:
	var encoded: Array = []
	for tile in positions:
		encoded.append([tile.x, tile.y])
	return JSON.stringify({"schema": SCHEMA, "positions": encoded})

func _atomic_write(path: String, data: String, folder: DirAccess) -> Error:
	if folder.is_link(path.get_file()) or DirAccess.dir_exists_absolute(path):
		return ERR_INVALID_PARAMETER
	# The original remains untouched until a complete temporary file is closed.
	# Keep it in the same directory so replacement uses the same filesystem.
	var temporary := "%s.tmp-%d-%d" % [path, OS.get_process_id(), Time.get_ticks_usec()]
	if FileAccess.file_exists(temporary) or folder.is_link(temporary.get_file()):
		return ERR_ALREADY_EXISTS
	var file := FileAccess.open(temporary, FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	file.store_string(data)
	file.flush()
	var result := file.get_error()
	file.close()
	if result == OK:
		result = DirAccess.rename_absolute(temporary, path)
	if result != OK:
		DirAccess.remove_absolute(temporary)
	return result

func read_snapshot(path: String) -> Dictionary:
	if not _valid_path(path):
		return {"ok": false, "error": ERR_INVALID_PARAMETER}
	var folder := DirAccess.open(SAVE_DIR)
	if folder != null and (folder.is_link(path.get_file()) or DirAccess.dir_exists_absolute(path)):
		return {"ok": false, "error": ERR_INVALID_PARAMETER}
	var current := _read_file(path, folder)
	if current.get("ok", false):
		return current
	var previous := _read_file(path + BACKUP_SUFFIX, folder)
	if previous.get("ok", false):
		previous["recovered"] = true
		return previous
	return current

func _read_file(path: String, folder: DirAccess) -> Dictionary:
	if folder != null and (folder.is_link(path.get_file()) or DirAccess.dir_exists_absolute(path)):
		return {"ok": false, "error": ERR_INVALID_PARAMETER}
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return {"ok": false, "error": FileAccess.get_open_error()}
	if file.get_length() > MAX_BYTES:
		return {"ok": false, "error": ERR_INVALID_DATA}
	var parser := JSON.new()
	if parser.parse(file.get_as_text()) != OK:
		return {"ok": false, "error": ERR_PARSE_ERROR}
	var data: Variant = parser.data
	if not (data is Dictionary) or data.size() != 2 or not _integer_coordinate(data.get("schema")) \
			or int(data.schema) != SCHEMA or not (data.get("positions") is Array) \
			or data.positions.size() > MAX_POSITIONS:
		return {"ok": false, "error": ERR_INVALID_DATA}
	var positions: Array[Vector2i] = []
	for pair: Variant in data.positions:
		if not (pair is Array) or pair.size() != 2 \
				or not _integer_coordinate(pair[0]) or not _integer_coordinate(pair[1]):
			return {"ok": false, "error": ERR_INVALID_DATA}
		positions.append(Vector2i(int(pair[0]), int(pair[1])))
	return {"ok": true, "positions": positions}

func _valid_path(path: String) -> bool:
	if not path.begins_with(SAVE_DIR + "/") or path.get_base_dir() != SAVE_DIR:
		return false
	var leaf := path.get_file()
	# One simple JSON filename; no nested paths, traversal or extension aliases.
	var stem := leaf.trim_suffix(".json")
	if path != SAVE_DIR + "/" + stem + ".json" or stem.length() > 48:
		return false
	if stem.is_empty():
		return false
	for character in stem:
		if not "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-".contains(character):
			return false
	var user_dir := DirAccess.open("user://")
	return user_dir != null and not user_dir.is_link("mira-assembly")

func _integer_coordinate(value: Variant) -> bool:
	# Godot's JSON decoder represents numbers as floats on read.
	return (value is int or value is float) and is_finite(float(value)) \
		and value >= -2147483648 and value <= 2147483647 and floor(float(value)) == float(value)
