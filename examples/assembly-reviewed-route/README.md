# Independent route-provider contract example

This developer-only example was written to the public Assembly `routes.cardinal` v1 contract. It uses backwards distance relaxation rather than GridSearch's FIFO predecessor traversal or Godot's AStarGrid2D. On the experiment's small rectangular boards (up to 1,024 cells), it returns shortest cardinal steps excluding the starting cell, without mutating the supplied obstacle keys. Invalid/blocked endpoints, no route and no movement return an empty array. The reference method is not intended for large maps.

## Review and register locally

This folder is **outside** the exported Assembly project and stays unregistered in MIRA. Ordinary MOD/share ZIPs and composition files cannot add provider code. An Assembly developer who has reviewed the source can use a clean throwaway copy of the Assembly project:

1. Copy `path_reviewed_relaxation.gd` and `verify_reviewed_route.gd` into that local project root.
2. In that copy's local `components.json` only, add this entry under `providers`: `"reviewed_relaxation": {"capability": "routes.cardinal", "contract": 1, "script": "path_reviewed_relaxation.gd"}`.
3. Copy the original `composition.json` to a separate file and change **only** `"routes"` to `"reviewed_relaxation"`. Use its absolute path below.

```sh
godot --headless --path /path/to/scratch-assembly --script res://verify_reviewed_route.gd -- --draft-preview --composition /abs/reviewed-composition.json
godot --path /path/to/scratch-assembly -- --draft-preview --composition /abs/reviewed-composition.json
```

The first command verifies the known obstacle detour against the built-in adapter, invalid routes, and that real Assembly input/order/movement methods send one scout across the original board without stepping through a blocked tile. It is not a native-window automation test and writes no checkpoints. The second command is a manual preview: select the first scout, right-click tile (22, 11), and watch it get there. Draft preview does not save. The normal project, trusted registry, and release export are unchanged.
