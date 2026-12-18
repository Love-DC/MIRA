import asyncio
from contextlib import contextmanager
import gc
import hashlib
import json
import os
from pathlib import Path
import tempfile
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_signed_release import CryptoSigner, LocalFixture, ORIGIN

if CryptoSigner is not None:
    from tuf.ngclient import Updater
    from tools import run_local_windows_preview as cli
    from tools.build_preview_feed import build_preview_feed
    from tools.stage_windows_release import stage_windows_release


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class LocalWindowsPreviewTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cache, self.store = self.home / "cache", self.home / "version-store"
        self.cache.mkdir(mode=0o700)
        self.store.mkdir(mode=0o700)
        (self.store / "blobs").mkdir(mode=0o700)
        self.backing = self.home / "private-review"
        self.backing.mkdir(mode=0o700)
        self.plan = self.backing / "approval.json"
        self.source = self.home / "release.zip"
        with ZipFile(self.source, "w") as z:
            z.writestr("demo.exe", b"Test bytes only; not an executable.")
        app, channel, seq = "external-demo", "preview", 7
        self.row = {"app_id": app, "channel": channel}
        stage_windows_release(self.source, self.home / "staged", app_id=app, channel=channel,
                              sequence=seq, version="0.1.0")
        self.feed = self.home / "feed"
        build_preview_feed(self.home / "staged", self.feed)
        self.root_file = self.feed / "metadata/root.json"
        self.document = dict(schema=1, scope="mira-local-windows-test", app_id=app, channel=channel,
                             platform="windows", arch="x86_64", publisher_sha256="a" * 64,
                             entrypoint="demo.exe", versions=[dict(sequence=seq, sidecars={},
                             sha256=hashlib.sha256(self.source.read_bytes()).hexdigest())])
        self.argv = ["--feed", ORIGIN, "--feed-root", str(self.root_file), "--feed-cache", str(self.cache),
                     "--version-store", str(self.store), "--approval", str(self.plan),
                     "--approval-sha256", self.write_plan(), "--install-sequence", str(seq)]
        self.enterContext(patch("platform_core.windows_game_install.os", SimpleNamespace(name="nt")))
        self.enterContext(patch.object(cli, "_windows_launch_supported", return_value=True))

    def write_plan(self, **changes):
        data = json.dumps({**self.document, **changes}).encode()
        self.plan.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def test_reject_before_desktop_and_before_cache_or_store_write(self):
        with patch.object(cli, "desktop_main") as desktop, patch.object(cli, "trusted_updater") as transport:
            for flag, value in (("--approval-sha256", "f" * 64), ("--install-sequence", "999"),
                                ("--feed", "http://untrusted.invalid/"), ("--version-store", str(self.cache)),
                                ("--feed-root", str(self.feed / "metadata/targets.json"))):
                argv = self.argv.copy()
                argv[argv.index(flag) + 1] = value
                with self.subTest(flag=flag), self.assertRaises(SystemExit) as error:
                    cli.main(argv)
                self.assertEqual(error.exception.code, 2)
            self.argv[self.argv.index("--approval-sha256") + 1] = self.write_plan(app_id="unbroken-frontier")
            with self.assertRaises(SystemExit) as error:
                cli.main(self.argv)
            self.assertEqual(error.exception.code, 2)
            desktop.assert_not_called()
            transport.assert_not_called()
        self.assertEqual(list(self.cache.iterdir()), [])
        self.assertEqual(list(self.store.iterdir()), [self.store / "blobs"])

    def test_configured_desktop_action_uses_exact_approved_tuf_artifact(self):
        files = {"/" + p.relative_to(self.feed).as_posix(): p.read_bytes()
                 for p in self.feed.rglob("*") if p.is_file()}
        fetcher = LocalFixture(files)

        @contextmanager
        def transport(feed, root, cache):
            self.assertEqual((feed, root, cache), (ORIGIN, self.root_file, self.cache))
            yield Updater(str(cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                          bootstrap=root.read_bytes(), fetcher=fetcher)

        with (patch.object(cli, "desktop_main") as desktop,
              patch.object(cli, "trusted_updater", side_effect=transport) as connection,
              patch("platform_core.windows_game_install.verify_installer") as signer,
              patch("platform_core.windows_game_install.subprocess.Popen") as process):
            cli.main(self.argv)
            host = desktop.call_args.kwargs["local_windows_test_launch"]
            connection.assert_not_called()
            signer.assert_not_called()
            self.assertFalse(host.store.pointer.exists())
            self.assertIsNone(host.install_candidate({"app_id": "other-app", "channel": "preview"}))
            self.assertIsNone(host.install_candidate({"app_id": "external-demo", "channel": "stable"}))
            offer = host.install_candidate(self.row)
            self.assertEqual(offer.sequence, 7)
            if os.environ.get("MIRA_TEST_TK") == "1":
                self.invoke_install_button(host, connection)
            else:
                installed = asyncio.run(host.install(self.row, offer))
                self.assertTrue(installed.available(self.row))
            self.assertEqual(host.store.state()["current"].sha256, offer.sha256)
            self.assertIn("/targets/artifacts/external-demo/preview/7/windows-x64.zip", fetcher.requests)
            signer.assert_called_once()
            process.assert_not_called()


    def test_configured_desktop_offer_uses_exact_approved_metadata_without_package(self):
        files = {"/" + p.relative_to(self.feed).as_posix(): p.read_bytes()
                 for p in self.feed.rglob("*") if p.is_file()}
        real_sha = self.document["versions"][0]["sha256"]
        raw_size = self.source.stat().st_size
        for approved, desired_sha in ((True, real_sha), (False, "1" * 64)):
            with self.subTest(approved=approved):
                fetcher = LocalFixture(files)

                @contextmanager
                def transport(feed, root, cache):
                    self.assertEqual((feed, root, cache), (ORIGIN, self.root_file, self.cache))
                    yield Updater(str(cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                                  bootstrap=root.read_bytes(), fetcher=fetcher)

                argv = self.argv.copy()
                versions = [dict(self.document["versions"][0], sha256=desired_sha)]
                argv[argv.index("--approval-sha256") + 1] = self.write_plan(versions=versions)
                with (patch.object(cli, "desktop_main") as desktop,
                      patch.object(cli, "trusted_updater", side_effect=transport) as connection,
                      patch("platform_core.windows_game_install.verify_installer") as signer,
                      patch("platform_core.windows_game_install.subprocess.Popen") as launch):
                    cli.main(argv)
                    host = desktop.call_args.kwargs["local_windows_test_launch"]
                    shown = host.install_candidate(self.row)
                    self.assertIsNotNone(shown)
                    connection.assert_not_called()
                    if os.environ.get("MIRA_TEST_TK") == "1":
                        self.inspect_visible_offer(host, connection, approved, raw_size)
                    elif approved:
                        info = host.install_offer_info(self.row, shown)
                        self.assertEqual((info.version, info.sequence, info.download_size), ("0.1.0", 7, raw_size))
                    else:
                        with self.assertRaisesRegex(ValueError, "独立批准不一致"):
                            host.install_offer_info(self.row, shown)
                    connection.assert_called_once()
                    self.assertTrue(any(path.endswith("/catalog.json") or path.endswith(".catalog.json")
                                        for path in fetcher.requests))
                    self.assertTrue(any(path.endswith("/preview.json") or path.endswith(".preview.json")
                                        for path in fetcher.requests))
                    self.assertFalse(any(path.endswith(".zip") for path in fetcher.requests))
                    self.assertFalse(host.store.pointer.exists())
                    self.assertEqual(list(host.store.blobs.iterdir()), [])
                    signer.assert_not_called()  # metadata is not native package installation approval
                    launch.assert_not_called()

    def inspect_visible_offer(self, host, connection, approved, raw_size):
        from desktop.app import _format_disk_space, make_window

        gc.collect()
        wrong = {"app_id": "other-app", "channel": "preview"}
        root, listing, _, controls = make_window([wrong, self.row], trusted=True, local_windows_test_launch=host)
        try:
            root.update()
            detail = listing.master.grid_slaves(row=1, column=1)[0]
            body = detail.nametowidget("description")
            button = detail.nametowidget("approved_offer_info")
            self.assertFalse(button.winfo_ismapped())
            button.invoke()
            connection.assert_not_called()
            listing.selection_clear(0, "end")
            listing.selection_set(1)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertTrue(button.winfo_viewable())
            self.assertTrue(button.instate(["!disabled"]))
            self.assertFalse(controls[0].instate(["disabled"]))
            x, y = button.winfo_width() // 2, button.winfo_height() // 2
            button.event_generate("<Enter>", x=x, y=y)
            button.event_generate("<ButtonPress-1>", x=x, y=y)
            root.update()
            button.event_generate("<ButtonRelease-1>", x=x, y=y)
            root.update()
            expected = ("候选版本：0.1.0（发行序号 7）" if approved
                        else "无法核实当前获批的候选版本信息")
            deadline = monotonic() + 5
            while monotonic() < deadline:
                root.update()
                description = body.get("1.0", "end")
                if expected in description and button.instate(["!disabled"]):
                    break
                sleep(0.01)
            else:
                self.fail(expected)
            self.assertIn("未下载或安装制品", description)
            self.assertNotIn(str(host.store.home), description)
            if approved:
                self.assertIn(f"签名清单下载大小：{_format_disk_space(raw_size)}", description)
                self.assertIn("不是安装所需空间", description)
            else:
                self.assertNotIn("候选版本：0.1.0", description)
                self.assertNotIn("签名清单下载大小", description)
            self.assertFalse(controls[0].instate(["disabled"]))
            self.assertTrue(controls[1].instate(["disabled"]))
        finally:
            for callback in root.tk.splitlist(root.tk.call("after", "info")):
                root.tk.call("after", "cancel", callback)
            root.destroy()

    def invoke_install_button(self, host, connection):
        from desktop.app import make_window
        gc.collect()
        wrong = {"app_id": "other-app", "channel": "preview"}
        root, listing, _, actions = make_window([wrong, self.row], trusted=True,
                                                local_windows_test_launch=host)
        try:
            def select(i):
                listing.selection_clear(0, "end")
                listing.selection_set(i)
                listing.event_generate("<<ListboxSelect>>")
                root.update()

            select(0)
            self.assertTrue(actions[0].instate(["disabled"]))
            select(1)
            self.assertEqual(str(actions[0].cget("text")), "安装已批准版本")
            self.assertFalse(actions[0].instate(["disabled"]))
            connection.assert_not_called()
            self.assertFalse(host.store.pointer.exists())
            actions[0].invoke()
            until = monotonic() + 3
            while monotonic() < until:
                root.update()
                if str(actions[1].cget("text")) == "启动已批准测试版":
                    break
                sleep(0.01)
            else:
                self.fail("Approved installation did not appear in the desktop")
        finally:
            for callback in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(callback)
            root.destroy()
