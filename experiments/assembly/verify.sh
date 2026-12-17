#!/usr/bin/env bash
# Invoke from the assembly project root, under a rendered Linux display.
set -euo pipefail
if [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then echo 'A rendered X11/Wayland display is required.' >&2; exit 2; fi
godot_bin=${GODOT_BIN:-godot}
profile=$(mktemp -d "${TMPDIR:-/tmp}/mira-smoke-XXXXXX")
evidence=$(mktemp -d "${TMPDIR:-/tmp}/mira-assembly-evidence-XXXXXX")
trap 'rm -rf -- "$profile"' EXIT
export XDG_DATA_HOME="$profile" MIRA_ASSEMBLY_EVIDENCE_DIR="$evidence"
printf 'Evidence: %s\n' "$evidence"
for stage in play restart; do
  args=("--mira-smoke-$stage")
  if [[ "$stage" == restart && "${MIRA_ASSEMBLY_DEFAULT_ONLY:-0}" != 1 ]]; then args+=(--alternate); fi
  timeout 55 "$godot_bin" --path "$PWD" --rendering-method gl_compatibility --audio-driver Dummy \
    --resolution 960x660 --script res://verify.gd -- "${args[@]}" 2>&1 | tee "$evidence/$stage.log"
done
