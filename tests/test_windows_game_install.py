"""An explicit non-UF Windows installation, using inert CI-only file inputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_signed_release as signed

if signed.CryptoSigner is not None:
    from tuf.ngclient import Updater

    from platform_core.version_store import VersionStore
    from platform_core.windows_game_install import install_approved_windows_app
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
    async def test_publish_complete_tree_only_after_independent_checks(self):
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
            dirs = [work / f"source-{i}" for i in (1, 2)]
            one, two = b"first fixture board", b"second fixture board"
            digests = [make_source(directory, i, tool_bytes, sidecar)
                       for i, (directory, sidecar) in enumerate(zip(dirs, (one, two)), 1)]
            feed = work / "feed"
            build_preview_series(tuple(dirs), feed)
            root = (feed / "1/metadata/root.json").read_bytes()
            inspector_calls = []

            def run_only_os_signature_tool(cmd, *args, **kwargs):
                self.assertIsInstance(cmd, list)
                self.assertEqual(Path(cmd[0]).name.lower(), "powershell.exe")
                self.assertIn("Get-AuthenticodeSignature", cmd[-1])
                inspector_calls.append("verified")
                return process_run(cmd, *args, **kwargs)

            async def choose(sequence, *, received_pin=pin, sidecar_pin=None, declared_store=install,
                             declared_arch="x86_64"):
                folder = feed / str(sequence)
                metadata = {"/" + path.relative_to(folder).as_posix(): path.read_bytes()
                            for path in folder.rglob("*") if path.is_file()}
                with TemporaryDirectory(dir=work) as cache:
                    updater = Updater(cache, signed.ORIGIN + "metadata/",
                                      target_base_url=signed.ORIGIN + "targets/",
                                      bootstrap=root, fetcher=signed.LocalFixture(metadata))
                    return await install_approved_windows_app(
                        updater, declared_store, platform="windows", arch=declared_arch,
                        approved_sequence=sequence,
                        approved_sha256=digests[sequence - 1], publisher_sha256=received_pin,
                        entrypoint=ENTRY,
                        sidecars={SIDECAR: sidecar_pin if sidecar_pin is not None
                                  else digest((one, two)[sequence - 1])})

            process_run = subprocess.run
            future = install.home / "installed" / digests[1]
            with patch("platform_core.windows_publisher.subprocess.run", side_effect=run_only_os_signature_tool):
                with self.assertRaisesRegex(ValueError, "explicit Windows x64"):
                    await choose(1, declared_arch="arm64")
                with self.assertRaisesRegex(ValueError, "应用或渠道未发布"):
                    await choose(1, declared_store=second)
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
            self.assertEqual(inspector_calls, ["verified"] * 4)
            self.assertIsNone(second.verified_state()["current"])
            self.assertFalse((second.home / "installed").exists())
            self.assertEqual(unrelated.read_bytes(), b"must remain untouched")
