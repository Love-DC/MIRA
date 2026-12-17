# Check a candidate Assembly adapter offline

Copy `example/` to a new directory, edit its `candidate.json` and `adapter.gd`, then run:

```sh
python experiments/assembly/tools/adapter_candidate/check_adapter.py /path/to/copied-example
```

The directory can be outside MIRA, and should contain only those two regular files, with no links. This small experimental check recognizes the v1 `routes.cardinal` and `vision.tiles` declaration and typed GDScript entry point. The example is a vision template, not a new shippable vision implementation.

A pass is only a packaging and interface shape check. The tool does **not** parse or execute GDScript, prove behavior, find hidden dependencies, assess license or safety, or register candidates. Use it only on a stable directory you control; do not treat it as a security sandbox. Review source and provenance before trusted behavioral testing.

## Optional: record the source and license bytes reviewed alongside a candidate

With local copies of the pinned [Symmetric Shadowcasting inputs](../../upstream/SymmetricShadowcasting.md),
run the existing verifier on the copied vision template:

```sh
python experiments/assembly/tools/verify_upstream.py --provider shadow_fog --source ./shadowcasting.py --license ./LICENSE.txt --candidate /path/to/copied-example > ./reviewed-inputs.json
python experiments/assembly/tools/verify_upstream.py --provider shadow_fog --source ./shadowcasting.py --license ./LICENSE.txt --candidate /path/to/copied-example --check-record ./reviewed-inputs.json
```

Keep the record outside the two-file candidate directory. This records the chosen
known upstream revision, original source and license hashes, and the exact
candidate manifest and script hashes. Use `--provider external` with the
[pinned GridSearch inputs](../../upstream/GridSearch.md) for a route candidate.
The verifier does not fetch files. A match means only these current local bytes
match the recorded values and built-in references. The record is not signed
and does not prove authorship, derivation, license compatibility, or permission
to distribute the candidate. Creating one is optional.

For a complete example pairing newly written vision with the reviewed route provider in a separate Godot project, see [the independent author fixture](../../../../docs/assembly-external-author-fixture.md).
