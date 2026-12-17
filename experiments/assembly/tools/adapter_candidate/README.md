# Check a candidate Assembly adapter offline

Copy `example/` to a new directory, edit its `candidate.json` and `adapter.gd`, then run:

```sh
python experiments/assembly/tools/adapter_candidate/check_adapter.py /path/to/copied-example
```

The directory can be outside MIRA, and should contain only those two regular files, with no links. This small experimental check recognizes the v1 `routes.cardinal` and `vision.tiles` declaration and typed GDScript entry point. The example is a vision template, not a new shippable vision implementation.

A pass is only a packaging and interface shape check. The tool does **not** parse or execute GDScript, prove behavior, find hidden dependencies, assess license or safety, or register candidates. Use it only on a stable directory you control; do not treat it as a security sandbox. Review source and provenance before trusted behavioral testing.
