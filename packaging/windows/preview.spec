# -*- mode: python ; coding: utf-8 -*-
"""Two Windows entry points sharing one PyInstaller runtime directory."""

import os
from pathlib import Path
import re
import subprocess
from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).resolve().parents[1]
fixture_directory = Path(os.environ["MIRA_PINNED_FIXTURES"]).resolve()
companion = os.environ.get("MIRA_PACK_CREATOR") == "1"
companion_root = root / "dist" / "MIRA-Composer"
extra = []
revision = None
try:
    git_env = dict(os.environ)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        git_env.pop(name, None)
    git = ["git", "-C", str(root), "rev-parse"]
    top = subprocess.run(git + ["--show-toplevel"], capture_output=True, env=git_env,
                         encoding="utf-8", check=True, timeout=5).stdout.strip()
    # An extracted source package nested within a different repository must
    # never pick up that repository's commit ID.
    if top and Path(top).resolve() == root:
        value = subprocess.run(git + ["--verify", "HEAD^{commit}"], capture_output=True, env=git_env,
                               encoding="ascii", check=True, timeout=5).stdout.strip()
        if re.fullmatch(r"[0-9a-f]{40}", value):
            revision = value
except (OSError, subprocess.SubprocessError, UnicodeError):
    pass

identity_dir = root / "build" / "mira-launcher-identity"
identity_dir.mkdir(parents=True, exist_ok=True)
(identity_dir / "mira_launcher_identity.py").write_text("REVISION = " + repr(revision) + "\n", encoding="ascii")
search = [str(identity_dir), str(root)]
if companion:
    from hashlib import file_digest

    if not (companion_root / "MIRA-Composer.exe").is_file():
        raise ValueError("Build the same-checkout paired Composer first.")
    pins = {}
    for path in companion_root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Unexpected link in companion build.")
        if path.is_file():
            with path.open("rb") as stream:
                pins[path.relative_to(companion_root).as_posix()] = file_digest(stream, "sha256").hexdigest()
    if "_internal/assembly-player/MIRA-Assembly.exe" not in pins:
        raise ValueError("The paired Windows player is missing.")
    # Freeze the verification data into the launcher PYZ, not an editable manifest.
    pin_dir = root / "build" / "mira-companion-pin"
    pin_dir.mkdir(parents=True, exist_ok=True)
    source = "FILES = " + repr(pins) + "\n"
    compile(source, "mira_companion_pin.py", "exec")
    (pin_dir / "mira_companion_pin.py").write_text(source, encoding="utf-8")
    search.append(str(pin_dir))
    extra.append((str(companion_root), "creator"))
a = Analysis(
    [str(root / "packaging/windows/entrypoint.py")],
    pathex=search,
    binaries=[],
    datas=[
        (str(root / "fixtures/preview"), "fixtures/preview"),
        (str(fixture_directory), "fixtures/platform-check-preview"),
    ] + extra,
    hiddenimports=collect_submodules("securesystemslib") + ["mira_launcher_identity"]
    + (["mira_companion_pin"] if companion else []),
)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FrontierHub",
          console=False, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FrontierHub-CLI",
          console=True, upx=False)
bundle = COLLECT(gui, cli, a.binaries, a.datas, name="FrontierHub", upx=False)
