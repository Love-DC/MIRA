# Reproduce a third-party vision adapter in a separate Assembly test project

This developer fixture pairs a small independently written cardinal-ray vision
adapter with the repository's [GridSearch-derived route provider](../experiments/assembly/upstream/GridSearch.md).
It does not register an external plugin in MIRA or promise that arbitrary
engines, terrain formats, or providers are interchangeable.

Use a checkout that includes the [example obstacle converter](../experiments/assembly/examples/blocked_cells.gd).
Create two fresh directories outside the checkout, `candidate/` and `trial/`.
Keep only these two files in `candidate/`:

**`candidate/candidate.json`**

```json
{
  "id": "cardinal_ray_vision",
  "capability": "vision.tiles",
  "contract": 1,
  "script": "adapter.gd"
}
```

**`candidate/adapter.gd`**

```gdscript
extends RefCounted
## Independently written example: visible only along unobstructed cardinal rays.
func visible_tiles(units: Array[Vector2i], bounds: Vector2i, blocked: Dictionary = {}) -> Dictionary:
	var visible := {}
	var area := Rect2i(Vector2i.ZERO, bounds)
	for observer in units:
		if not area.has_point(observer):
			continue
		visible[observer] = true
		for direction: Vector2i in [Vector2i.UP, Vector2i.RIGHT, Vector2i.DOWN, Vector2i.LEFT]:
			for length in range(1, 4):
				var tile: Vector2i = observer + direction * length
				if not area.has_point(tile):
					break
				visible[tile] = true
				if blocked.has(tile):
					break
	return visible
```

At the MIRA repository root run:

```sh
python experiments/assembly/tools/adapter_candidate/check_adapter.py /path/to/candidate
```

The check confirms shape without executing the new script. Save the following
project file as **`trial/project.godot`**:

```ini
config_version=5
[application]
config/name="MIRA author fixture"
[rendering]
renderer/rendering_method="gl_compatibility"
```

Copy the reviewed `candidate/adapter.gd` into `trial/`. In the same directory
copy the checkout's
[`experiments/assembly/path_external.gd`](../experiments/assembly/path_external.gd)
and [`experiments/assembly/examples/blocked_cells.gd`](../experiments/assembly/examples/blocked_cells.gd).
Keep the existing GridSearch attribution and [MIT notice](../experiments/assembly/upstream/GridSearch-LICENSE.txt)
with the trial if you share it. Do not replace the copied route provider with
code you have not reviewed.

Save this as **`trial/probe.gd`**. The explicit initialization and append for
`Array[Vector2i]` matter: a conditional expression yielding an untyped
`Array` may compile but fail on assignment at runtime.

```gdscript
extends SceneTree
const ROUTES = preload("res://path_external.gd")
const VISIBILITY = preload("res://adapter.gd")
const WIRING = preload("res://blocked_cells.gd")

func _initialize() -> void:
	var bounds := Vector2i(5, 3)
	var dense := {}
	for y in range(bounds.y):
		for x in range(bounds.x):
			dense[Vector2i(x, y)] = false
	dense[Vector2i(2, 1)] = true
	dense.make_read_only()
	var obstacles := WIRING.blocked_cells(dense)
	obstacles.make_read_only()
	var route = ROUTES.new()
	var vision = VISIBILITY.new()
	var origin := Vector2i(1, 1)
	var goal := Vector2i(3, 1)
	var original_positions: Array[Vector2i] = [origin]
	original_positions.make_read_only()
	var starting_sight: Dictionary = vision.visible_tiles(original_positions, bounds, obstacles)
	var path: Array[Vector2i] = route.find_route(origin, goal, bounds, obstacles)
	var final_positions: Array[Vector2i] = []
	if not path.is_empty():
		final_positions.append(path.back())
	final_positions.make_read_only()
	var final_sight: Dictionary = vision.visible_tiles(final_positions, bounds, obstacles)
	var passthrough: Array[Vector2i] = route.find_route(origin, goal, bounds, dense)
	var expected := (starting_sight.has(Vector2i(2, 1)) and not starting_sight.has(goal)
		and path.size() == 4 and not path.has(Vector2i(2, 1))
		and final_sight.has(goal) and passthrough.is_empty())
	print("MIRA_EXTERNAL_AUTHOR start_sees_wall=%s start_sees_goal=%s detour_steps=%s goal_seen_after_move=%s unconverted_steps=%s" %
		[starting_sight.has(Vector2i(2, 1)), starting_sight.has(goal), path.size(), final_sight.has(goal), passthrough.size()])
	quit(0 if expected else 1)
```

With Godot 4.7.2 run:

```sh
godot --headless --path /path/to/trial --script res://probe.gd
```

Expect exit 0 and:

```text
MIRA_EXTERNAL_AUTHOR start_sees_wall=true start_sees_goal=false detour_steps=4 goal_seen_after_move=true unconverted_steps=0
```

As a negative input, edit just the candidate's `contract` to `2` and rerun the
Python shape check. Expect exit 1. No original project or save is changed by
the trial. The example vision intentionally illuminates cardinal rays, not
every cell in a circle; that policy is not part of the v1 data shape.
