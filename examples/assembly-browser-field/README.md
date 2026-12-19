# Offline Assembly field in a second runtime

Open `index.html` from a local checkout in a desktop browser. No server, download at runtime, Godot, build tools or MIRA installation is needed.

1. Pick [the existing authored fixture](../assembly-authored-field/field.txt) with the file picker. To try an authored field work instead, first use the established `field_work.py extract WORK OUTPUT.txt` operation from the [authored-field example](../assembly-authored-field/README.md).
2. Click a gray wall: movement is refused. Click B: the scout follows free orthogonal cells and the status reports arrival. In the bundled fixture A is (4,4), B is (7,10), with zero-based coordinates; the shortest route is 9 steps.
3. Try a file with two B markers and no A: it is refused, and the previous map is no longer active. CRLF and LF line endings are supported.

This is a separate, geometry-only consumer of the same explicit 24×32 ASCII map. Its local tile movement demonstrates the map is not bound to the Godot renderer. It does not interpret or run Assembly component identities, fog, lineage, scripts, URLs or saves. It does not publish a public interoperability spec. Nothing is uploaded, written back or saved.
