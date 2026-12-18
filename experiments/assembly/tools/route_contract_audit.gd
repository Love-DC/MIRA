# SPDX-License-Identifier: MIT
extends SceneTree
## Read-only developer audit of the two shipped, known local providers.

const PROBE := preload("res://tools/route_contract_probe.gd")
const ASTAR := preload("res://path_grid.gd")
const GRIDSEARCH := preload("res://path_external.gd")

func _initialize() -> void:
	if not OS.get_cmdline_user_args().is_empty():
		printerr("This audit accepts no provider, script, or other arguments.")
		quit(2)
		return
	var witness: Dictionary = PROBE.witness()
	print("MIRA_ROUTE_CONTRACT_WITNESS ties_accepted=%d false_bypass_caught=%d mutation_caught=%d" %
			[int(witness["ties_accepted"]), int(witness["false_bypass_caught"]), int(witness["mutation_caught"])])
	var valid: bool = witness["ties_accepted"] and witness["false_bypass_caught"] and witness["mutation_caught"]
	var providers := {"grid_astar": ASTAR, "external": GRIDSEARCH}
	for id: String in providers:
		var result: Dictionary = PROBE.run(providers[id].new())
		print("MIRA_ROUTE_CONTRACT id=%s false_key=%d null_key=%d input_unchanged=%d" %
				[id, int(result["false_key"]), int(result["null_key"]), int(result["input_unchanged"])])
		valid = valid and result["false_key"] and result["null_key"] and result["input_unchanged"]
	quit(0 if valid else 1)
