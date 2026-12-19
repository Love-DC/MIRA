extends RefCounted
## Tiny training objective for the known Canal Crossings map. No saved state.

const ZONE := Rect2i(24, 10, 3, 3)
const BEACON := Vector2i(25, 11)
const SITES := {"east_relay": ZONE, "lower_relay": Rect2i(24, 18, 3, 3)}
const SPLIT_SITE := "split_relay"
const SCOUTS_REQUIRED := 2
const PANEL := Rect2(810, 463, 140, 165)
const PROGRESS_SIZE := 26

static func occupied_tiles(cells: Array[Vector2i], zone: Rect2i = ZONE) -> int:
	var occupied := {}
	for cell in cells:
		if zone.has_point(cell):
			occupied[cell] = true
	return occupied.size()

static func occupied_stations(cells: Array[Vector2i], zones: Array[Rect2i]) -> int:
	var occupied := 0
	for zone in zones:
		if occupied_tiles(cells, zone) > 0:
			occupied += 1
	return occupied


static func feedback(count: int, split := false) -> String:
	if count >= SCOUTS_REQUIRED:
		return "Relay complete: 2/2"
	return ("Staffed relays: %d/2" if split else "At relay: %d/2") % count

static func wants_simplified_chinese(locale: String) -> bool:
	var parts := locale.replace("-", "_").to_lower().split("_", false)
	if parts.is_empty() or parts[0] != "zh" or "hant" in parts:
		return false
	return "hans" in parts or not ("tw" in parts or "hk" in parts or "mo" in parts)


static func panel_lines(count: int, chinese: bool, split := false, sample := false) -> Array[Dictionary]:
	var complete := count >= SCOUTS_REQUIRED
	if split:
		return [
			{"text": "分站值守" if chinese else "SPLIT RELAY", "y": 485, "size": 18, "accent": true},
			{"text": "单击选一人" if chinese else "Click one scout.", "y": 512, "size": 15, "accent": false},
			{"text": "右键点金色区" if chinese else "Right-click a relay.", "y": 535, "size": 15, "accent": false},
			{"text": "每站各留一人。" if chinese else "One at each relay.", "y": 558, "size": 15, "accent": false},
			{"text": ("中继完成" if chinese else "Relay complete") if complete
				else ("已值守" if chinese else "Staffed relays"), "y": 581, "size": 15, "accent": true},
			{"text": "%d/%d" % [count, SCOUTS_REQUIRED], "y": 618, "size": PROGRESS_SIZE, "accent": true},
		]
	return [
		{"text": "水道中继" if chinese else "CANAL RELAY", "y": 485, "size": 18, "accent": true},
		{"text": ("框选两名侦察员" if chinese else "Drag around both.") if sample else
			("派两名侦察员" if chinese else "Bring both scouts"), "y": 512, "size": 15, "accent": false},
		{"text": ("右键点金色区" if chinese else "Right-click gold.") if sample else
			("到金色标记处。" if chinese else "to the gold mark."), "y": 537, "size": 15, "accent": false},
		{"text": ("中继完成" if chinese else "Relay complete") if complete
			else ("已到达" if chinese else "At relay"), "y": 562, "size": 15, "accent": true},
		{"text": "%d/%d" % [count, SCOUTS_REQUIRED], "y": 603, "size": PROGRESS_SIZE, "accent": true},
	]


static func simplified_chinese_font(locale: String, split := false, sample := false) -> Font:
	if not wants_simplified_chinese(locale):
		return null
	var font := SystemFont.new()
	font.font_names = PackedStringArray([
		"Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC",
		"PingFang SC", "SimSun", "WenQuanYi Micro Hei",
	])
	# Only use the host font when it can draw every task string; never ship a system font.
	for count in [0, SCOUTS_REQUIRED]:
		for line in panel_lines(count, true, split, sample):
			var text: String = line["text"]
			for i in text.length():
				if not font.has_char(text.unicode_at(i)):
					return null
	return font
