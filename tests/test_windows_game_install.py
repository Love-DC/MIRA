"""An explicit non-UF Windows installation, using inert CI-only file inputs."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_signed_release as signed

if signed.CryptoSigner is not None:
    from tuf.ngclient import Updater

    from platform_core.local_windows_approval import read_local_windows_approval
    from platform_core.version_store import VersionStore
    from platform_core.windows_game_install import (install_approved_windows_app,
                                                   rollback_approved_windows_app,
                                                   uninstall_approved_windows_app,
                                                   verify_approved_windows_launch)
    from tools.build_preview_feed import build_preview_series


APP = "independent-install-probe"
ENTRY = "test-app.exe"
SIDECAR = "content/board.txt"
MANIFEST = f"releases/{APP}/preview.json"


def digest(value):
    return hashlib.sha256(value).hexdigest()


def make_source(directory, sequence, tool, sidecar):
    target = f"artifacts/{APP}/preview/{sequence}/demo.zip"
    archive = directory / target
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as package:
        package.writestr(ENTRY, tool)
        package.writestr(SIDECAR, sidecar)
    payload = archive.read_bytes()
    for path, content in {
        "catalog.json": dict(schema=1, apps=[dict(app_id=APP, channel="preview", manifest=MANIFEST)]),
        MANIFEST: dict(schema=1, app_id=APP, channel="preview", sequence=sequence, version=f"{sequence}-test",
                       artifacts=[dict(target=target, platform="windows", arch="x86_64", kind="zip",
                                       size=len(payload), sha256=digest(payload))]),
    }.items():
        output = directory / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(content), encoding="utf-8")
    return digest(payload)


@unittest.skipUnless(os.name == "nt" and signed.CryptoSigner is not None
                     and os.environ.get("GITHUB_ACTIONS") == "true"
                     and os.environ.get("MIRA_NATIVE_SIGNED_FIXTURE"),
                     "requires the isolated native Windows fixture job")
class IndependentNoLaunchInstallTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_approval_for_install_rollback_launch_probe_and_uninstall(self):
        runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        tool = Path(os.environ["MIRA_NATIVE_SIGNED_FIXTURE"]).resolve(strict=True)
        self.assertTrue(tool.is_relative_to(runner))
        pin = os.environ["MIRA_NATIVE_PUBLISHER_SHA256"]
        tool_bytes = tool.read_bytes()
        with TemporaryDirectory(dir=runner) as tmp:
            work = Path(tmp)
            install = VersionStore(work / "install-probe", APP, "preview")
            second = VersionStore(work / "different-application", "separate-local-app", "preview")
            unrelated = work / "player-save.txt"
            unrelated.write_bytes(b"must remain untouched")
            dirs = [work / f"source-{i}" for i in (1, 2, 3)]
            one, two, three = b"first fixture board", b"second fixture board", b"third fixture board"
            digests = [make_source(directory, i, tool_bytes, sidecar)
                       for i, (directory, sidecar) in enumerate(zip(dirs, (one, two, three)), 1)]
            feed = work / "feed"
            build_preview_series(tuple(dirs), feed)
            root = (feed / "1/metadata/root.json").read_bytes()
            # Owner-authored test approval is distinct from the TUF catalogue.
            # Its expected digest is supplied independently from these test bytes.
            local_source = dict(schema=1, scope="mira-local-windows-test", app_id=APP,
                                channel="preview", platform="windows", arch="x86_64",
                                entrypoint=ENTRY, publisher_sha256=pin, versions=[
                                    dict(sequence=i, sha256=value, sidecars={SIDECAR: digest(sidecar)})
                                    for i, (value, sidecar) in enumerate(zip(digests, (one, two, three)), 1)
                                ])
            local_file = work / "operator-owned-approval.json"
            approved_bytes = json.dumps(local_source).encode()
            approved_hash = digest(approved_bytes)
            local_file.write_bytes(approved_bytes)
            approval = read_local_windows_approval(local_file, expected_sha256=approved_hash)
            local_file.write_bytes(approved_bytes + b"\n")
            with self.assertRaisesRegex(ValueError, "independent SHA-256"):
                read_local_windows_approval(local_file, expected_sha256=approved_hash)
            self.assertFalse(install.pointer.exists())
            local_file.write_bytes(approved_bytes)
            inspector_calls = []

            def run_only_os_signature_tool(cmd, *args, **kwargs):
                self.assertIsInstance(cmd, list)
                self.assertEqual(Path(cmd[0]).name.lower(), "powershell.exe")
                self.assertIn("Get-AuthenticodeSignature", cmd[-1])
                inspector_calls.append("verified")
                return process_run(cmd, *args, **kwargs)

            async def choose(sequence, *, received_pin=None, sidecar_pin=None, declared_store=install,
                             declared_arch=None, mismatched_tuf_test=False):
                folder = feed / str(sequence)
                metadata = {"/" + path.relative_to(folder).as_posix(): path.read_bytes()
                            for path in folder.rglob("*") if path.is_file()}
                with TemporaryDirectory(dir=work) as cache:
                    updater = Updater(cache, signed.ORIGIN + "metadata/",
                                      target_base_url=signed.ORIGIN + "targets/",
                                      bootstrap=root, fetcher=signed.LocalFixture(metadata))
                    # The raw override preserves the lower-level TUF mismatch test.
                    owner = install if mismatched_tuf_test else declared_store
                    options = approval.version_options(owner, sequence=sequence)
                    if received_pin is not None:
                        options["publisher_sha256"] = received_pin
                    if declared_arch is not None:
                        options["arch"] = declared_arch
                    if sidecar_pin is not None:
                        options["sidecars"] = {SIDECAR: sidecar_pin}
                    return await install_approved_windows_app(updater, declared_store, **options)

            process_run = subprocess.run
            future = install.home / "installed" / digests[1]
            with patch("platform_core.windows_publisher.subprocess.run", side_effect=run_only_os_signature_tool):
                with self.assertRaisesRegex(ValueError, "explicit Windows x64"):
                    await choose(1, declared_arch="arm64")
                with self.assertRaisesRegex(ValueError, "local approval does not belong"):
                    await choose(1, declared_store=second)
                with self.assertRaisesRegex(ValueError, "应用或渠道未发布"):
                    await choose(1, declared_store=second, mismatched_tuf_test=True)
                self.assertFalse(install.pointer.exists())
                self.assertFalse(second.pointer.exists())
                first = await choose(1)
                self.assertEqual(first.record, install.verified_state()["current"])
                self.assertEqual((first.directory / ENTRY).read_bytes(), tool_bytes)
                self.assertEqual((first.directory / SIDECAR).read_bytes(), one)
                old_pointer = install.pointer.read_bytes()
                wrong_pin = ("0" if pin[0] != "0" else "1") + pin[1:]

                with self.assertRaisesRegex(ValueError, "independently pinned publisher"):
                    await choose(2, received_pin=wrong_pin)
                self.assertFalse(future.exists())
                self.assertEqual(install.pointer.read_bytes(), old_pointer)

                with self.assertRaisesRegex(ValueError, "sidecar does not match"):
                    await choose(2, sidecar_pin=digest(one))
                self.assertFalse(future.exists())
                self.assertEqual(install.pointer.read_bytes(), old_pointer)

                future.mkdir()
                retained = future / "already-present.txt"
                retained.write_text("preexisting draft", encoding="utf-8")
                with self.assertRaises(FileExistsError):
                    await choose(2)
                self.assertEqual(retained.read_text(encoding="utf-8"), "preexisting draft")
                self.assertEqual(install.pointer.read_bytes(), old_pointer)
                retained.unlink()
                future.rmdir()

                def reject_publication(*_):
                    self.assertEqual((future / SIDECAR).read_bytes(), two)
                    self.assertEqual(install.pointer.read_bytes(), old_pointer)
                    raise OSError("injected activity-record write failure")

                with patch.object(install, "_commit", side_effect=reject_publication), \
                        self.assertRaisesRegex(OSError, "activity-record write failure"):
                    await choose(2)
                self.assertFalse(future.exists())
                self.assertEqual(install.pointer.read_bytes(), old_pointer)
                self.assertEqual({p.name for p in install.blobs.iterdir()}, {first.record.sha256})

                replacement = await choose(2)
                self.assertEqual(replacement.directory, future)
                self.assertEqual((replacement.directory / SIDECAR).read_bytes(), two)
                self.assertEqual((first.directory / SIDECAR).read_bytes(), one)
                self.assertEqual(install.verified_state(),
                                 {"current": replacement.record, "previous": first.record, "highest": 2})

                latest_pointer = install.pointer.read_bytes()

                async def undo(*, accepted_sha=None, accepted_pin=None):
                    options = approval.version_options(install, sequence=1)
                    if accepted_sha is not None:
                        options["approved_sha256"] = accepted_sha
                    if accepted_pin is not None:
                        options["publisher_sha256"] = accepted_pin
                    return await rollback_approved_windows_app(install, **options)

                def assert_current_version_unchanged():
                    self.assertEqual(install.pointer.read_bytes(), latest_pointer)
                    self.assertEqual(install.verified_state()["current"], replacement.record)
                    self.assertEqual(install.verified_state()["highest"], 2)
                    self.assertEqual((replacement.directory / SIDECAR).read_bytes(), two)
                    self.assertEqual(unrelated.read_bytes(), b"must remain untouched")

                with self.assertRaisesRegex(ValueError, "changed since approval"):
                    await undo(accepted_sha=digests[1])
                assert_current_version_unchanged()

                quarantined = first.directory.with_name("test-hidden-old-tree")
                first.directory.rename(quarantined)
                try:
                    with self.assertRaisesRegex(ValueError, "previous installed Windows tree is missing"):
                        await undo()
                    self.assertFalse(first.directory.exists())
                    assert_current_version_unchanged()
                finally:
                    quarantined.rename(first.directory)

                old_sidecar = first.directory / SIDECAR
                old_sidecar.write_bytes(b"first fixture tampered")
                with self.assertRaisesRegex(ValueError, "sidecar does not match"):
                    await undo()
                self.assertEqual(old_sidecar.read_bytes(), b"first fixture tampered")
                assert_current_version_unchanged()
                old_sidecar.write_bytes(one)

                unexpected = first.directory / "unapproved.dll"
                unexpected.write_bytes(b"unapproved fixture data")
                with self.assertRaisesRegex(ValueError, "files differ from the explicit app policy"):
                    await undo()
                self.assertTrue(unexpected.is_file())
                assert_current_version_unchanged()
                unexpected.unlink()

                old_entry = first.directory / ENTRY
                old_entry.write_bytes(b"not the cached executable")
                with self.assertRaisesRegex(ValueError, "executable differs"):
                    await undo()
                self.assertEqual(old_entry.read_bytes(), b"not the cached executable")
                assert_current_version_unchanged()
                old_entry.write_bytes(tool_bytes)

                with self.assertRaisesRegex(ValueError, "independently pinned publisher"):
                    await undo(accepted_pin=wrong_pin)
                assert_current_version_unchanged()
                restored = await undo()
                self.assertEqual(restored, first)
                self.assertEqual(install.verified_state(),
                                 {"current": first.record, "previous": replacement.record, "highest": 2})
                self.assertEqual((first.directory / SIDECAR).read_bytes(), one)
                self.assertEqual((replacement.directory / SIDECAR).read_bytes(), two)

                pointer_before_probe = install.pointer.read_bytes()

                def readiness(sequence=1):
                    return verify_approved_windows_launch(install, **approval.version_options(
                        install, sequence=sequence))

                # B is still installed but no longer active after the rollback.
                with self.assertRaisesRegex(ValueError, "differs from the explicit approval"):
                    readiness(2)
                self.assertEqual(readiness(),
                                 {"app_id": APP, "channel": "preview", "version": "1-test",
                                  "sequence": 1, "sha256": digests[0], "launch": "not-performed"})

                old_sidecar.write_bytes(b"changed before launch")
                with self.assertRaisesRegex(ValueError, "sidecar does not match"):
                    readiness()
                self.assertEqual(old_sidecar.read_bytes(), b"changed before launch")
                old_sidecar.write_bytes(one)

                old_entry.write_bytes(b"modified before launch")
                with self.assertRaisesRegex(ValueError, "executable differs"):
                    readiness()
                self.assertEqual(old_entry.read_bytes(), b"modified before launch")
                old_entry.write_bytes(tool_bytes)

                # Simulate observing a concurrent selector at the final read.
                approved = install.verified_state()
                changed = {"current": replacement.record, "previous": first.record, "highest": 2}
                with patch.object(install, "verified_state", side_effect=[approved, changed]), \
                        self.assertRaisesRegex(ValueError, "changed during verification"):
                    readiness()
                self.assertEqual(install.pointer.read_bytes(), pointer_before_probe)
                self.assertEqual(install.verified_state(), approved)
                self.assertFalse((install.home / ".writer").exists())

                cache_a = install.blobs / digests[0]
                cache_b = install.blobs / digests[1]
                untouched_cache = {p: p.read_bytes() for p in (cache_a, cache_b)}
                other_app = second.home / "installed" / "other-app-file"
                other_app.parent.mkdir()
                other_app.write_bytes(b"other application contents")
                platform_file = work / "platform" / "mira"
                platform_file.parent.mkdir()
                platform_file.write_bytes(b"independent platform content")
                orphan = install.home / "installed" / "untracked-tree" / "keep.txt"
                orphan.parent.mkdir()
                orphan.write_bytes(b"unrelated orphan contents")

                def uninstall(current=1, previous=2):
                    return uninstall_approved_windows_app(install, **approval.uninstall_options(
                        install, current=current, previous=previous))

                with self.assertRaisesRegex(ValueError, "do not match the installed version records"):
                    uninstall(current=1, previous=None)
                self.assertTrue(first.directory.is_dir() and replacement.directory.is_dir())

                hidden_tree = first.directory.with_name("missing-before-uninstall")
                first.directory.rename(hidden_tree)
                try:
                    with self.assertRaises(FileNotFoundError):
                        uninstall()
                    self.assertEqual(install.pointer.read_bytes(), pointer_before_probe)
                    self.assertTrue(replacement.directory.is_dir())
                finally:
                    hidden_tree.rename(first.directory)

                extra = replacement.directory / "possible-local-save.txt"
                extra.write_bytes(b"do not delete unknown content")
                with self.assertRaisesRegex(ValueError, "files differ from the explicit app policy"):
                    uninstall()
                self.assertEqual(extra.read_bytes(), b"do not delete unknown content")
                self.assertEqual(install.pointer.read_bytes(), pointer_before_probe)
                self.assertTrue(first.directory.is_dir() and replacement.directory.is_dir())
                extra.unlink()

                extra_empty = replacement.directory / "empty-personal-folder"
                extra_empty.mkdir()
                with self.assertRaisesRegex(ValueError, "unapproved directory"):
                    uninstall()
                self.assertTrue(extra_empty.is_dir())
                self.assertEqual(install.pointer.read_bytes(), pointer_before_probe)
                self.assertTrue(first.directory.is_dir() and replacement.directory.is_dir())
                extra_empty.rmdir()

                with patch.object(install, "_commit", side_effect=OSError("inactive ledger commit failed")), \
                        self.assertRaisesRegex(OSError, "ledger commit failed"):
                    uninstall()
                self.assertEqual(install.pointer.read_bytes(), pointer_before_probe)
                self.assertTrue(first.directory.is_dir() and replacement.directory.is_dir())

                real_rmtree = shutil.rmtree

                def locked_tree(path, *args, **kwargs):
                    if Path(path) == replacement.directory:
                        raise PermissionError("one approved version is locked")
                    return real_rmtree(path, *args, **kwargs)

                with patch("platform_core.windows_game_install.shutil.rmtree", side_effect=locked_tree):
                    partial = uninstall()
                self.assertEqual((partial.highest, partial.removed, partial.remaining),
                                 (2, (digests[0],), (digests[1],)))
                self.assertFalse(first.directory.exists())
                self.assertEqual((replacement.directory / SIDECAR).read_bytes(), two)

                reopened = VersionStore(install.home, APP, "preview", create=False)
                self.assertEqual(reopened.verified_state(), {"current": None, "previous": None, "highest": 2})
                with self.assertRaisesRegex(ValueError, "可恢复"):
                    await undo()
                for old_sequence in (1, 2):
                    with self.assertRaisesRegex(ValueError, "does not advance"):
                        await choose(old_sequence)
                last = await choose(3)
                self.assertEqual((last.directory / SIDECAR).read_bytes(), three)
                done = uninstall(current=3, previous=None)
                self.assertEqual((done.highest, done.removed, done.remaining), (3, (digests[2],), ()))
                self.assertFalse(last.directory.exists())
                self.assertEqual(reopened.verified_state(), {"current": None, "previous": None, "highest": 3})
                self.assertEqual((replacement.directory / SIDECAR).read_bytes(), two)
                self.assertEqual({p: p.read_bytes() for p in (cache_a, cache_b)}, untouched_cache)
                self.assertEqual((other_app.read_bytes(), platform_file.read_bytes(), orphan.read_bytes()),
                                 (b"other application contents", b"independent platform content",
                                  b"unrelated orphan contents"))
            self.assertEqual(inspector_calls, ["verified"] * 9)
            self.assertIsNone(second.verified_state()["current"])
            self.assertTrue((second.home / "installed" / "other-app-file").is_file())
            self.assertEqual(unrelated.read_bytes(), b"must remain untouched")
