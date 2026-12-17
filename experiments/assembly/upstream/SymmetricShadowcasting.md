# Symmetric Shadowcasting provenance

- Author: [Albert Ford](https://www.albertford.com/shadowcasting/).
- Source: [370417/symmetric-shadowcasting, shadowcasting.py](https://github.com/370417/symmetric-shadowcasting/blob/691243e65969a377a0a69a0ebd53ea00205d36f3/shadowcasting.py), pinned commit `691243e65969a377a0a69a0ebd53ea00205d36f3`, SHA-256 `801ed5d474c077480eecd3e97e59f39fb53f5abb67a49ec6bbf675f6669521ce`.
- License: [CC0 1.0](https://github.com/370417/symmetric-shadowcasting/blob/691243e65969a377a0a69a0ebd53ea00205d36f3/LICENSE.txt), preserved verbatim in [SymmetricShadowcasting-CC0.txt](SymmetricShadowcasting-CC0.txt), SHA-256 `a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499`.

The optional `shadow_fog` provider ports the original quadrant transforms, rational slope transitions, and tile symmetry checks to Godot 4 GDScript. It uses an explicit row stack, clips output to the board and the existing Euclidean radius of 3 tiles, and reads a snapshot of blocked terrain. Opaque tiles and visible floor are observed; exploration history remains the caller's responsibility. The default radial rule does not consider blocked terrain and is unchanged. The provider does not require Python or external runtime dependencies.

## Reproduce the upstream input check

Save the raw [shadowcasting.py](https://raw.githubusercontent.com/370417/symmetric-shadowcasting/691243e65969a377a0a69a0ebd53ea00205d36f3/shadowcasting.py) and [LICENSE.txt](https://raw.githubusercontent.com/370417/symmetric-shadowcasting/691243e65969a377a0a69a0ebd53ea00205d36f3/LICENSE.txt) without converting their bytes. From the MIRA repository, with Python 3.11+:

```sh
python experiments/assembly/tools/verify_upstream.py --provider shadow_fog --source "/path/to/shadowcasting.py" --license "/path/to/LICENSE.txt"
```

This works offline and checks both upstream files plus the exact bundled CC0 notice. It never imports or executes the original source. See the [experiment README](../README.md) for launching the adapter itself.
