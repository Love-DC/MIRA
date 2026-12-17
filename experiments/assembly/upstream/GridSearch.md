# GridSearch upstream provenance

- Upstream: [gabrielegilardi/GridSearch](https://github.com/gabrielegilardi/GridSearch).
- Pinned commit: `c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a`.
- Source: [Code_Python/GridSearch.py](https://github.com/gabrielegilardi/GridSearch/blob/c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a/Code_Python/GridSearch.py), methods `GridSearch.bfs` and `GridSearch.get_path`.
- Original source SHA-256: `3e80c82369585edb6b90be17dced8c4644c274f69d6bcb9588d93c74a99f5d92`.
- License: [MIT, Copyright (c) 2020 Gabriele Gilardi](https://github.com/gabrielegilardi/GridSearch/blob/c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a/LICENSE); original notice preserved in [GridSearch-LICENSE.txt](GridSearch-LICENSE.txt).

The experiment transliterates the upstream FIFO traversal, record-on-enqueue predecessor table, and reverse predecessor reconstruction into Godot 4 GDScript in `../path_external.gd`. It uses a fixed order of four cardinal offsets, an indexed array for the FIFO, a rectangular boundary and an input obstacle dictionary instead of file-based wall layout. The route excludes the starting tile. The adapter has no dependency on the launcher, Python, NumPy, or the original game. It does not use Godot's built-in pathfinders.

## Reproduce the upstream input check

Save the raw [GridSearch.py](https://raw.githubusercontent.com/gabrielegilardi/GridSearch/c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a/Code_Python/GridSearch.py) and [LICENSE](https://raw.githubusercontent.com/gabrielegilardi/GridSearch/c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a/LICENSE) to a local directory. Use the raw files rather than copying rendered text or converting line endings. After that, the following works offline from the MIRA repository with Python 3.11+:

```
python experiments/assembly/tools/verify_upstream.py --source "/path/to/GridSearch.py" --license "/path/to/LICENSE"
python experiments/assembly/tools/verify_upstream_test.py
```

Both original inputs must match their pinned SHA-256 values, and the notice included in MIRA must match the same MIT license bytes. A mismatch exits with status 1 and identifies the affected file. The verifier does not download or execute anything, validate the adapter's behavior, or assess the license of any other component. The assembly and adapter run instructions are in the [experiment README](../README.md).
