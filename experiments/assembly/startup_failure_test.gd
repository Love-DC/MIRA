extends SceneTree
## Exercise the actual Player launch arguments and scene tree, not a duplicated model.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	TranslationServer.set_locale("en_US")
	var player: Node2D = load("res://main.tscn").instantiate()
	root.add_child(player)
	await process_frame
	await process_frame
	var panel := player.get_node_or_null("StartupFailure") as PanelContainer
	var cells: Array[Vector2i] = player.call("unit_cells")
	var slot: String = player.call("snapshot_path")
	if "--expect-normal" in OS.get_cmdline_user_args():
		var normal := panel == null and cells.size() == 2 and not slot.is_empty()
		print("MIRA_PLAYER_STARTUP normal=%d" % int(normal))
		quit(0 if normal else 1)
		return
	if panel == null:
		printerr("MIRA_PLAYER_STARTUP no failure panel")
		quit(1)
		return
	var title := panel.find_child("Title", true, false) as Label
	var reason := panel.find_child("Reason", true, false) as Label
	var recovery := panel.find_child("Recovery", true, false) as Label
	var safety := panel.find_child("Safety", true, false) as Label
	var shown := panel.is_visible_in_tree() and title != null and title.text == "This work did not open" \
		and reason != null and reason.text == "Composition contains an unknown field." \
		and recovery != null and "reopen the work in Creator" in recovery.text \
		and safety != null and "No fallback map" in safety.text
	var no_fallback := cells.is_empty() and slot.is_empty()
	print("MIRA_PLAYER_STARTUP recovery=%d no_fallback=%d" % [int(shown), int(no_fallback)])

	TranslationServer.set_locale("zh_CN")
	var localized_player: Node2D = load("res://main.tscn").instantiate()
	root.add_child(localized_player)
	await process_frame
	await process_frame
	var localized_panel := localized_player.get_node_or_null("StartupFailure") as PanelContainer
	if localized_panel == null:
		quit(1)
		return
	var localized_title := localized_panel.find_child("Title", true, false) as Label
	var localized_reason := localized_panel.find_child("Reason", true, false) as Label
	var localized_recovery := localized_panel.find_child("Recovery", true, false) as Label
	var localized_safety := localized_panel.find_child("Safety", true, false) as Label
	var chinese := localized_title != null and localized_title.text == "未能打开这个作品" \
		and localized_title.has_theme_font_override("font") and localized_recovery != null \
		and "回到创作器重新打开作品" in localized_recovery.text and localized_safety != null \
		and "未读取或更改进度" in localized_safety.text
	var exact_reason := localized_reason != null and localized_reason.text == "Composition contains an unknown field."
	# Windows CI has hosted CJK fonts. Hosts without those fonts may use the English fallback.
	var local_help := chinese or (OS.get_name() != "Windows" and localized_title != null \
		and localized_title.text == "This work did not open")
	print("MIRA_PLAYER_STARTUP_LOCALE chinese=%d exact_reason=%d" % [int(chinese), int(exact_reason)])
	quit(0 if shown and no_fallback and local_help and exact_reason else 1)
