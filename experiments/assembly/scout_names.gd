extends RefCounted
## Names affect drawing only. The sole path is the validated composition's sibling.

const LIMIT := 256

static func from_selection(selection: String) -> Dictionary:
	var names: Array[String] = []
	var result := {"names": names, "invalid": false}
	if selection.is_empty():
		return result
	var path := selection + ".names.json"
	var parent := DirAccess.open(path.get_base_dir())
	if parent == null:
		return result
	if parent.is_link(path.get_file()) or DirAccess.dir_exists_absolute(path):
		result.invalid = true
		return result
	if not FileAccess.file_exists(path):
		return result
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null or file.get_length() > LIMIT:
		result.invalid = true
		return result
	var payload := file.get_buffer(LIMIT + 1)
	if payload.size() > LIMIT:
		result.invalid = true
		return result
	var value: Variant = JSON.parse_string(payload.get_string_from_utf8())
	if not value is Dictionary or value.keys() != ["scout_names"]:
		result.invalid = true
		return result
	var entries: Variant = value["scout_names"]
	if not entries is Array or entries.size() != 2:
		result.invalid = true
		return result
	var matcher := RegEx.new()
	if matcher.compile("\\A[\\p{L}\\p{N}][\\p{L}\\p{M}\\p{N} .·'–-]{0,15}\\z") != OK:
		result.invalid = true
		return result
	for entry in entries:
		if not entry is String or entry != entry.strip_edges() or matcher.search(entry) == null:
			result.invalid = true
			return result
		names.append(entry)
	return result

static func _covers(font: Font, names: Array[String]) -> bool:
	for name in names:
		for i in name.length():
			if not font.has_char(name.unicode_at(i)):
				return false
	return true

static func font_for(names: Array[String]) -> Font:
	if _covers(ThemeDB.fallback_font, names):
		return ThemeDB.fallback_font
	var local := SystemFont.new()
	local.font_names = PackedStringArray([
		"Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC",
		"PingFang SC", "SimSun", "WenQuanYi Micro Hei",
	])
	return local if _covers(local, names) else null
