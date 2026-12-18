import json
import re
import sys
from pathlib import Path

from desktop.app import main
from platform_core.fixture_install import _verified


def bundled_fixture(root):
    """Expose only both unmodified preview fixtures shipped beside this executable."""
    directory = root / "fixtures" / "platform-check-preview"
    try:
        for slot in ("A", "B"):
            if directory.is_symlink() or (directory / slot).is_symlink():
                return None
            _verified(directory / slot / "platform-check.exe", slot)
    except (OSError, ValueError):
        return None
    return directory


def packaged_build_revision(frozen_root):
    if frozen_root is None:
        return None
    try:
        from mira_launcher_identity import REVISION
    except ImportError:
        return None
    if type(REVISION) is str and re.fullmatch(r"[0-9a-f]{40}", REVISION):
        return REVISION
    return None


def run(argv):
    frozen_root = getattr(sys, "_MEIPASS", None)
    build_revision = packaged_build_revision(frozen_root)
    if argv == ["--build-info"]:
        print(json.dumps({"build_base_commit": build_revision}, ensure_ascii=False))
        return
    root = Path(frozen_root) if frozen_root is not None else Path(__file__).resolve().parents[2]
    fixture = bundled_fixture(root) if frozen_root is not None else None
    if argv == ["--check-bundled-fixtures"]:
        if fixture is None:
            raise SystemExit("Missing or invalid bundled Platform Check preview fixtures")
        print("Bundled Platform Check A/B pins verified")
        return
    options = {}
    if build_revision is not None:
        options["build_revision"] = build_revision
    if frozen_root is not None:
        from desktop.bundled_creator import _verified as verified_creator, creator_action
        try:
            from mira_companion_pin import FILES
        except ModuleNotFoundError:
            FILES = {}
        if argv == ["--check-bundled-creator"]:
            if not FILES:
                if (root / "creator").exists():
                    raise SystemExit("Unpaired files present in standard launcher")
                print("creator=absent")
                return
            try:
                verified_creator(root, FILES)
            except (OSError, ValueError):
                raise SystemExit("Installed bundled creator is missing or changed")
            print("creator=verified")
            return
        if FILES:
            action = creator_action(root, FILES)
            if action is not None:
                options["open_creator"] = action
    if frozen_root is not None and sys.platform == "win32":
        from desktop.windows_private_mod_library import open_private_parent
        options["prepare_private_mod_parent"] = open_private_parent
    if frozen_root is not None and fixture is None:
        options["default_fixture_unavailable"] = True
    try:
        main(argv, default_catalog=root / "fixtures" / "preview", default_fixture_dir=fixture, **options)
    except SystemExit as error:
        # PyInstaller's Windows GUI has no stderr: argparse's existing startup
        # failure otherwise exits without telling the player what to do.
        if error.code == 2 and not argv and frozen_root is not None and sys.platform == "win32" and sys.stderr is None:
            _show_preview_startup_error()
        raise


def _show_preview_startup_error():
    from ctypes import c_int, c_uint, c_void_p, c_wchar_p, windll

    try:
        dialog = windll.user32.MessageBoxW
        dialog.argtypes = (c_void_p, c_wchar_p, c_wchar_p, c_uint)
        dialog.restype = c_int
        dialog(
            None,
            "无法读取 MIRA 预览所需的应用目录。请从原来的可信渠道重新获取安装包，再安装 MIRA。",
            "无法打开 MIRA",
            0x10,  # MB_ICONERROR, one OK button.
        )
    except OSError:
        # A failed diagnostic must not replace the original exit code.
        pass


if __name__ == "__main__":
    run(sys.argv[1:])
