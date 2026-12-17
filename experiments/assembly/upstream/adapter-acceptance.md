# Reproduce adapter behavior acceptance

From the MIRA checkout with [Godot 4.7.2](https://godotengine.org/download/archive/4.7.2-stable/):

```sh
godot --headless --path experiments/assembly --script res://adapter_acceptance_test.gd
```

Expect `MIRA_ADAPTER_ACCEPTANCE passed=20/20` and exit 0. The test checks the actual bundled adapters and their declared capabilities. It neither imports the upstream Python code nor starts a game session, touches saves, or opens a network connection.

- **GridSearch and Godot A*:** a 5 × 5 grid, with a wall at x=2 and just one gap at y=4, has one shortest path from (1,1) to (3,1): down three, right two, up three. The returned sequence excludes the start and contains those exact eight cells. Closing the gap, targeting the wall, or targeting an out-of-bounds cell returns an empty route.
- **Symmetric Shadowcasting and radial fog:** on a one-row, five-tile map with a wall at x=2, the observer at x=1 sees x=0,1,2 with shadow fog and x=0 through 4 with radial fog. Mirroring the observer to x=3 mirrors the shadow mask. The wall is itself visible; adding both observers or removing the wall reveals all five tiles.

These are hand-calculated contract fixtures, not equivalence claims for every input or performance tests. To verify the pinned source and licenses separately, follow [GridSearch provenance](GridSearch.md) and [Symmetric Shadowcasting provenance](SymmetricShadowcasting.md).
