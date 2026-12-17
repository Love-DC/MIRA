# Reproduce adapter behavior acceptance

From the MIRA checkout with [Godot 4.7.2](https://godotengine.org/download/archive/4.7.2-stable/):

```sh
godot --headless --path experiments/assembly --script res://adapter_acceptance_test.gd
```

Expect `MIRA_ADAPTER_ACCEPTANCE passed=28/28` and exit 0. The test checks the actual bundled adapters and their declared capabilities. It neither imports the upstream Python code nor starts a game session, touches saves, or opens a network connection.

- **GridSearch and Godot A*:** a 5 × 5 grid, with a wall at x=2 and just one gap at y=4, has one shortest path from (1,1) to (3,1): down three, right two, up three. The returned sequence excludes the start and contains those exact eight cells. Closing the gap, targeting the wall, or targeting an out-of-bounds cell returns an empty route.
- **Symmetric Shadowcasting and radial fog:** on a one-row, five-tile map with a wall at x=2, the observer at x=1 sees x=0,1,2 with shadow fog and x=0 through 4 with radial fog. Mirroring the observer to x=3 mirrors the shadow mask. The wall is itself visible; adding both observers or removing the wall reveals all five tiles.

These are hand-calculated contract fixtures, not equivalence claims for every input or performance tests. To verify the pinned source and licenses separately, follow [GridSearch provenance](GridSearch.md) and [Symmetric Shadowcasting provenance](SymmetricShadowcasting.md).

## Wire a different map to the v1 route and vision providers

The built-in map's `build_chunk()` returns **dense** world-tile flags: a key
exists for every in-bounds tile in the chunk, including open tiles whose value
is `false`. The `routes.cardinal` and `vision.tiles` v1 adapters expect a
**sparse** obstacle dictionary, where key presence means blocked. The two are
not interchangeable.

Use the [example converter](../examples/blocked_cells.gd) on the terrain output
before passing it to an adapter. For multiple chunks, convert and combine their
obstacle keys. This creates a new dictionary without editing the map data.
All coordinates are 0-based integer world tiles; bounds are exclusive from
`(0, 0)`. Choose bounds consistent with the actual supplied map. Route searches
return cardinal steps excluding the start. Vision returns current visible
tiles only; its caller owns exploration history. Providers must not modify the
caller's obstacles or observer positions.

Compatibility is per capability and exact version: an implementation declaring
`routes.cardinal` v2 is not accepted in the v1 slot merely because the method
name matches. Radial and shadow fog intentionally differ on walls even when both
use the same version. These are Assembly v1 boundaries, not general engine rules.
