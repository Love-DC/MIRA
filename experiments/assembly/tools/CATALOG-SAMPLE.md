# Assembly Field as an offline MIRA catalog entry

Assembly Field is independent of Unbroken Frontier and Platform Check. Download
and unpack the public **MIRA-Assembly-windows-x64** artifact from a successful
**MIRA Assembly Windows preview** run. This is not the Composer artifact. Keep
its source commit, checksum and upstream notices alongside the executable.

From the repository root, run:

```text
python -m experiments.assembly.tools.build_catalog_sample --export path/to/unpacked-assembly --output path/to/new-catalog
python -m platform_core.catalog path/to/new-catalog
python -m desktop.app --catalog path/to/new-catalog --headless
```

The normal MIRA catalog reader should return the single
`mira-assembly-field` preview entry with `installable: false` and
`launchable: false`. The catalog sample is a portable ZIP plus standard release
metadata and integrity hashes. It does not provide a trusted release feed, sign
the export, add an installation exception or start the executable. The shipped
Assembly Field game can be played independently of MIRA from its official
standalone preview.

The catalog sequence is fixed to one for this standalone sample; it does not
advertise an official update channel. This builder checks local consistency, not
publisher identity. Use only the public export from a known repository/Actions run.
