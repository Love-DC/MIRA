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


def run(argv):
    frozen_root = getattr(sys, "_MEIPASS", None)
    root = Path(frozen_root) if frozen_root is not None else Path(__file__).resolve().parents[2]
    fixture = bundled_fixture(root) if frozen_root is not None else None
    if argv == ["--check-bundled-fixtures"]:
        if fixture is None:
            raise SystemExit("Missing or invalid bundled Platform Check preview fixtures")
        print("Bundled Platform Check A/B pins verified")
        return
    options = {}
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
    main(argv, default_catalog=root / "fixtures" / "preview", default_fixture_dir=fixture, **options)


if __name__ == "__main__":
    run(sys.argv[1:])
