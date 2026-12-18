extends SceneTree
## Exercise the actual Player launch arguments and scene tree, not a duplicated model.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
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
	quit(0 if shown and no_fallback else 1)
