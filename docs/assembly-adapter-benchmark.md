# Assembly providers: fixed headless benchmark

From the repository root with Godot 4.7.2, run:

```sh
godot --headless --path experiments/assembly --script res://adapter_benchmark.gd
```

No external assets, account, network, or additional tools. The probe uses the
bundled 32×24 map (49 obstacles), deterministic starts near its ridge, and
deterministic destinations across the map. It checks that both routing adapters
give equal lengths, each step stays in bounds and avoids obstacles, and both
vision adapters include each observer and return in-bounds visible cells. A
separate wall check requires the two vision policies to disagree behind a wall.
Expect `MIRA_ASSEMBLY_BENCH errors=0`; no timing is a pass/fail condition.

For each provider and size, four warm-up batches are discarded and 25 batches are
sampled. Route batches include one full query per unit; vision batches compute
one union for all observers. Output reports p50/p95 of the whole batch, in µs,
not averaged per unit or represented as frames. Correctness checks run outside
the timing samples.

## Example: three isolated Linux runs

Ranges of batch p50 values (milliseconds), Godot 4.7.2 release binary:

| Units | Godot A* | GridSearch-derived BFS | Radial vision | Shadow vision | Route total steps | Radial / shadow visible tiles |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 0.029–0.031 | 0.773–0.851 | 0.018–0.019 | 0.048–0.052 | 40 | 36 / 30 |
| 16 | 0.529–0.593 | 9.526–13.698 | 0.143–0.249 | 0.470–0.502 | 508 | 92 / 84 |
| 64 | 1.920–2.378 | 37.593–41.737 | 0.579–1.011 | 2.022–3.054 | 1786 | 176 / 156 |

At 64 units, observed route p95 was 2.467–2.874 ms for A* and
46.728–54.972 ms for BFS. The latter demonstrates a working external adapter,
not a recommendation for large batches. Default A* is unchanged. If bulk orders
later need improvement, try a per-frame work budget and measure both peak
frame time and time to finish all orders before choosing a policy.

This is a bounded, headless microbenchmark. It measures neither frame rate nor
rendering, input, gameplay performance, huge worlds, or Windows equivalence.
Repeat locally instead of treating these timings as a regression threshold.
