# Assembly experiment: rendered smoke
Run from the assembly project directory on a Linux desktop with Godot 4 and a rendered display:

```sh
./verify.sh
```

The script creates an isolated XDG data directory, records screenshots and logs in a separate fresh evidence directory, and removes only the disposable profile it created. The first process drag-selects both units, chooses the external provider, disables fog, sends one right-click movement order, saves with F5, moves scouts again, and reloads with F9. The second process checks an independent PID and matching save SHA, then starts with the same configured composition and reloads the expected positions via F9. Runtime P/F toggles do not change the assigned save slot.

Each run commands real movement from the west to (18,5), a destination opposite a blocked ridge cell. The test checks actual sampled tiles cross the ridge through one of its two passages, with no blocked tile observed. Set `MIRA_ASSEMBLY_DEFAULT_ONLY=1` for the built-in provider; the normal invocation requires the external provider. Timing is one small local smoke, not a throughput benchmark. No other game's code, textures or saves are needed. The demo checkpoints positions only; composition is separate. This does not prove a Windows executable, large-map performance or every provider.

## Recorded verification

Historical proof (before composition-specific slots): Godot **4.7.2**, Linux X11, 960×660. With each routing provider, the initial rendered run passed 16 checks and the independent process passed 6. Both routes crossed a real gap at the ridge; F9 restored unit positions after further movement, without rewriting the snapshot or changing the running composition. These are repeatable input-driven checks, not a human playtest. The exported Linux standalone binary additionally passed both composition smokes from a directory that held only the executable.

![Both scouts selected with the native route provider and fog active](assembly-evidence/selected-with-fog.png)

![Independent process restored positions with the external route provider and fog absent](assembly-evidence/restored-with-external-route.png)
