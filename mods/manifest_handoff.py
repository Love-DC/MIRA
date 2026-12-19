"""Stage one selected data-only MOD for manual handoff; never touch a game."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from mods import profile
from mods.library_profiles import private_library
from mods.preset_handoff import _small_file
from tools.mod_creator import validate


def stage_local_manifest(library: Path, record: tuple[str, int, str]) -> Path:
    """Copy exact, reverified local bytes under the ID in a fresh private staging directory."""
    mod_id, version, digest = record
    profile.need(profile.identity(mod_id) and profile.version(version)
                 and isinstance(digest, str) and profile.DIGEST.fullmatch(digest),
                 "无效的本地 MOD 记录")
    library = private_library(library)
    parent = private_library(library.parent)
    original = _small_file(library / (digest + ".json"), profile.MAX)
    profile.need(sha256(original).hexdigest() == digest, "本地清单内容已变化")
    with TemporaryDirectory(prefix="mira-verify-mod-export-") as scratch:
        snapshot = Path(scratch) / "manifest.json"
        snapshot.write_bytes(original)
        canonical, descriptor = validate(snapshot)
    profile.need(canonical == original
                 and (descriptor["id"], descriptor["version"], descriptor["sha256"]) == record,
                 "本地清单和所选版本不一致")

    # Use only a fresh directory in MIRA's own private area, never a game path.
    stage = Path(mkdtemp(prefix="mira-mod-export-", dir=parent))
    target = stage / (mod_id + ".json")
    created = None
    try:
        with target.open("xb") as stream:
            created = os.fstat(stream.fileno())
            stream.write(original)
    except OSError:
        if created is not None and created.st_ino:
            try:
                if os.path.samestat(created, target.lstat()):
                    target.unlink()
            except OSError:
                pass
        try:
            stage.rmdir()
        except OSError:
            pass
        raise
    return target


def checked_staged_manifest_folder(library: Path, path: Path, record: tuple[str, int, str]) -> Path:
    """Use only the recent, unchanged handoff and its exact originating record."""
    mod_id, version, digest = record
    profile.need(profile.identity(mod_id) and profile.version(version)
                 and isinstance(digest, str) and profile.DIGEST.fullmatch(digest),
                 "无效的本地 MOD 记录")
    library = private_library(library)
    parent = private_library(library.parent)
    folder = path.parent
    profile.need(folder.parent == parent and folder.name.startswith("mira-mod-export-")
                 and path.name == mod_id + ".json", "不是刚刚另存的清单")
    private_library(folder)
    source = _small_file(library / (digest + ".json"), profile.MAX)
    staged = _small_file(path, profile.MAX)
    profile.need(staged == source and sha256(source).hexdigest() == digest, "源清单或交接文件已变化")
    return folder
