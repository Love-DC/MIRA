# Assembly: immediate routing versus fixed per-frame budget

```sh
godot --headless --path experiments/assembly --script res://adapter_frame_budget.gd
```

Run from the repository root with Godot 4.7.2. The probe needs no account,
external assets, or network. It uses the same 32×24 Assembly map, deterministic
orders, and GridSearch-derived BFS as the [batch benchmark](assembly-adapter-benchmark.md).
It does not modify the game loop or choose a policy for the shipped game.

The scene tree runs actual headless `process_frame` signals with a 60 FPS cap.
Immediate mode computes all paths on one frame; budgeted mode computes at most
eight and waits for the next engine frame. After one warm-up per policy,
seven trials alternate which policy goes first. The probe uses monotonic time
from one frame entry to the next, including the interval after the final work
frame, and separately reports query work and elapsed time to finish all paths.
The idle frame metrics make scheduler jitter visible. Expect
`route_outputs_equal=true`: the complete path sequences match in both policies
and end at every requested destination.

## Observed in three isolated Linux runs

Ranges in milliseconds. Worst frame is the largest actual interval across the
seven trials in each run; completion is the median elapsed time across those
trials.

| Orders | Policy | Work frames | Worst observed frame | Median time to finish |
| ---: | --- | ---: | ---: | ---: |
| 2 | Immediate | 1 | 16.7–17.7 | 0.92–1.04 |
| 2 | Budget 8 | 1 | 16.9–17.8 | 0.94–1.15 |
| 64 | Immediate | 1 | 48.0–52.0 | 37.9–42.2 |
| 64 | Budget 8 | 8 | 17.0–24.1 | 121.9–122.4 |

For a 64-order burst, the budget reduced the worst observed gap but deferred
the final result by about 80 ms. Two orders already fit in a single work frame
in both modes, with no observed benefit from splitting. This is not advice
to replace default A*, a rendering or input-latency benchmark, nor an
acceptance threshold. It is evidence to consider only if large bursts
become common in actual player use.
