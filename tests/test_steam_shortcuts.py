"""No real Steam, Windows protocol registration, or player state in these tests."""
from contextlib import suppress
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from desktop.app import make_window
from desktop import steam_shortcuts as steam
from platform_core.catalog import validate_catalog


class SteamShortcutTests(unittest.TestCase):
    def test_strict_app_id_and_title(self):
        self.assertEqual(steam.steam_uri("1"), "steam://run/1")
        self.assertEqual(steam.steam_uri("4294967295"), "steam://run/4294967295")
        for value in (1, "", "0", "0001", "4294967296", "12345678901", "１", "١", "+1", "1 ",
                      "1\n", "1\u200b", "steam://run/123", "123//--arg", "123?q=x", r"C:\game.exe", "123/"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                steam.steam_uri(value)
        for value in ("", " ", "标题\n续", "游戏\u202Eabc", "a" * 61, "游戏\x00"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                steam._title(value)
        self.assertEqual(steam._title("本地游戏 1"), "本地游戏 1")

    def test_shortcut_accepts_only_numeric_or_official_steam_store_game_links(self):
        good = {
            "42": "42",
            "https://store.steampowered.com/app/1": "1",
            "https://STORE.steampowered.com/app/4294967295/An_Example/?snr=1#details": "4294967295",
            "https://store.steampowered.com/app/42/%E6%B5%8B%E8%AF%95": "42",
        }
        for value, expected in good.items():
            with self.subTest(value=value):
                self.assertEqual(steam._shortcut_app_id(value), expected)
        for value in (
            "https://store.steampowered.com.evil.example/app/42",
            "https://store.steampowered.com@evil.example/app/42",
            "https://fake@store.steampowered.com/app/42",
            "https://store.steampowered.com:443/app/42",
            r"https://store.steampowered.com\@evil.example/app/42",
            "\nhttps://store.steampowered.com/app/42",
            "http://store.steampowered.com/app/42",
            "//store.steampowered.com/app/42",
            "https://store.steampowered.com/sub/42",
            "https://store.steampowered.com/app/00042",
            "https://store.steampowered.com/app/4294967296",
            "https://store.steampowered.com/app/%34%32",
            "https://store.steampowered.com/app/42/../43",
            "steam://run/42",
            None,
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                steam._shortcut_app_id(value)

    def test_store_search_uses_only_a_fixed_official_origin_and_encoded_text(self):
        query = "星露谷 &app=2#fragment=https://else.invalid"
        url = urlsplit(steam._store_search_url(query))
        self.assertEqual((url.scheme, url.netloc, url.path, url.fragment),
                         ("https", "store.steampowered.com", "/search/", ""))
        self.assertEqual(parse_qs(url.query, strict_parsing=True), {"term": [query]})
        for invalid in ("", "  ", "first\nsecond", "a" * 61):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                steam._store_search_url(invalid)

    def test_selected_game_store_page_requires_windows_and_numeric_id(self):
        with patch.object(steam, "is_windows", return_value=True), \
                patch.object(steam.os, "startfile", create=True) as dispatch:
            for invalid in ("123?x=1", "steam://run/123", "https://store.steampowered.com/app/123/"):
                with self.assertRaises(ValueError):
                    steam._open_store_page(invalid)
            dispatch.assert_not_called()
            steam._open_store_page("123")
            dispatch.assert_called_once_with("https://store.steampowered.com/app/123/", "open")
        with patch.object(steam, "is_windows", return_value=False), \
                patch.object(steam.os, "startfile", create=True) as dispatch:
            with self.assertRaises(ValueError):
                steam._open_store_page("123")
            dispatch.assert_not_called()

    def test_catalog_does_not_authorize_and_other_platform_cannot_open(self):
        with self.assertRaises(ValueError):
            validate_catalog({"schema": 1, "apps": [{"app_id": "foreign-game", "channel": "preview",
                             "manifest": "releases/foreign-game/preview.json", "steam_app_id": "222"}]})
        with patch.object(steam, "is_windows", return_value=False),                 patch.object(steam.os, "startfile", create=True) as dispatch:
            with self.assertRaises(ValueError):
                steam._open("222")
            dispatch.assert_not_called()

    def test_damaged_preferences_not_an_external_command(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "shortcuts.json"
            path.write_text('{"steam://run/123//--arg":"external"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                steam._load(path)
            self.assertEqual(path.read_text(encoding="utf-8"), '{"steam://run/123//--arg":"external"}')

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_windows_mouse_add_select_open_remove_and_reopen(self):
        import tkinter as tk

        def click(control, x=5, y=5):
            control.update()
            self.assertTrue(control.winfo_ismapped())
            control.event_generate("<Enter>", x=x, y=y)
            control.event_generate("<ButtonPress-1>", x=x, y=y)
            control.update()
            control.event_generate("<ButtonRelease-1>", x=x, y=y)
            control.update()

        def panel(root):
            content = next(child for child in root.winfo_children()
                           if str(child).endswith(".steam_shortcuts_panel"))
            return content.nametowidget("controls")

        def root_library(windows):
            with patch.object(steam, "is_windows", return_value=windows):
                root, listing, _, actions = make_window([{"app_id": "unbroken-frontier", "channel": "preview"}])
            self.addCleanup(lambda: safe_destroy(root))
            return root, listing, actions

        def safe_destroy(widget):
            with suppress(tk.TclError):
                widget.destroy()

        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        prefs = home / "MIRA" / "steam-shortcuts.json"
        untouched = [home / "other-game.sav", home / "my-mod.zip", home / "store-status.json"]
        for item in untouched:
            item.write_bytes(b"keep")
        self.enterContext(patch.object(steam, "_settings", return_value=prefs))
        dispatch = self.enterContext(patch.object(steam.os, "startfile", create=True))
        root, library, actions = root_library(False)
        self.assertNotIn("steam_shortcuts", library.master.children)
        self.assertTrue(actions[1].instate(["disabled"]))
        safe_destroy(root)

        root, library, actions = root_library(True)
        click(library.master.nametowidget("steam_shortcuts"))
        view = panel(root)
        self.assertFalse(prefs.exists())
        title = view.nametowidget("game_title")
        search = view.nametowidget("search_steam_store")
        status = view.nametowidget("steam_status")
        with patch.object(steam, "is_windows", return_value=True):
            click(search)
            dispatch.assert_not_called()
            self.assertIn("请输入", status.cget("text"))
            title.insert(0, "我的试玩 &title=other")
            click(search)
            url, verb = dispatch.call_args.args
            self.assertEqual(verb, "open")
            parsed = urlsplit(url)
            self.assertEqual((parsed.scheme, parsed.netloc, parsed.path),
                             ("https", "store.steampowered.com", "/search/"))
            self.assertEqual(parse_qs(parsed.query), {"term": ["我的试玩 &title=other"]})
            self.assertIn("链接粘贴回来", status.cget("text"))
            self.assertFalse(prefs.exists())
            dispatch.assert_called_once()
            dispatch.reset_mock()
            dispatch.side_effect = OSError("unavailable default browser")
            click(search)
            self.assertIn("无法打开默认浏览器", status.cget("text"))
            self.assertFalse(prefs.exists())
            dispatch.reset_mock(side_effect=True)
        title.delete(0, "end")
        title.insert(0, "我的试玩")
        app = view.nametowidget("steam_app_id")
        app.insert(0, "123//--arg")
        click(view.nametowidget("add_steam_game"))
        self.assertFalse(prefs.exists())
        app.delete(0, "end")
        app.insert(0, "https://store.steampowered.com.example/app/123/")
        click(view.nametowidget("add_steam_game"))
        self.assertFalse(prefs.exists())
        app.delete(0, "end")
        app.insert(0, "https://store.steampowered.com/app/123/Example/?snr=1")
        click(view.nametowidget("add_steam_game"))
        self.assertEqual(json.loads(prefs.read_bytes()), {"123": "我的试玩"})
        view.nametowidget("game_title").insert(0, "重复 ID")
        app.insert(0, "123")
        click(view.nametowidget("add_steam_game"))
        self.assertIn("已有快捷方式", view.nametowidget("steam_status").cget("text"))
        self.assertEqual(json.loads(prefs.read_bytes()), {"123": "我的试玩"})
        dispatch.assert_not_called()
        self.assertTrue(actions[1].instate(["disabled"]))
        safe_destroy(root)

        steam._save(prefs, {"123": "我的试玩", "222": "蚀边"})
        root, library, _ = root_library(True)
        click(library.master.nametowidget("steam_shortcuts"))
        view = panel(root)
        games = view.nametowidget("steam_games")
        launch = view.nametowidget("open_steam_game")
        rename = view.nametowidget("rename_steam_title")
        rename_button = view.nametowidget("rename_steam_game")
        self.assertEqual(games.get(0), "我的试玩 · 123")
        self.assertTrue(launch.instate(["disabled"]))
        self.assertTrue(rename_button.instate(["disabled"]))
        click(games)
        self.assertFalse(launch.instate(["disabled"]))
        self.assertEqual(rename.get(), "我的试玩")
        before = prefs.read_bytes()
        rename.delete(0, "end")
        click(rename_button)
        self.assertEqual(prefs.read_bytes(), before)
        rename.insert(0, "重命名版")
        click(rename_button)
        self.assertEqual(json.loads(prefs.read_bytes()), {"123": "重命名版", "222": "蚀边"})
        self.assertEqual(games.curselection(), (1,))
        self.assertEqual(games.get(1), "重命名版 · 123")
        self.assertEqual(rename.get(), "重命名版")
        dispatch.assert_not_called()
        store_page = view.nametowidget("open_selected_steam_store")
        with patch.object(steam, "is_windows", return_value=True):
            unchanged = prefs.read_bytes()
            click(store_page)
            dispatch.assert_called_once_with("https://store.steampowered.com/app/123/", "open")
            self.assertEqual(prefs.read_bytes(), unchanged)
            dispatch.reset_mock()
            games.selection_clear(0, "end")
            games.event_generate("<<ListboxSelect>>")
            click(store_page)
            self.assertTrue(store_page.instate(["disabled"]))
            dispatch.assert_not_called()
            click(games, y=games.bbox(1)[1] + 2)
            self.assertEqual(games.curselection(), (1,))

        steam._save(prefs, {"123": "外部修改版", "222": "蚀边"})
        rename.delete(0, "end")
        rename.insert(0, "不应覆盖")
        click(rename_button)
        self.assertEqual(json.loads(prefs.read_bytes()), {"123": "外部修改版", "222": "蚀边"})
        self.assertIn("已在别处修改", view.nametowidget("steam_status").cget("text"))
        safe_destroy(root)
        root, library, _ = root_library(True)
        click(library.master.nametowidget("steam_shortcuts"))
        view = panel(root)
        games = view.nametowidget("steam_games")
        launch = view.nametowidget("open_steam_game")
        self.assertEqual(games.get(0), "外部修改版 · 123")
        click(games)
        dispatch.assert_not_called()
        with patch.object(steam, "is_windows", return_value=True):
            click(launch)
            dispatch.assert_called_once_with("steam://run/123")
            dispatch.side_effect = FileNotFoundError("no handler")
            click(launch)
            self.assertEqual(dispatch.call_count, 2)
            self.assertIn("无法打开 Steam", view.nametowidget("steam_status").cget("text"))
        click(view.nametowidget("remove_steam_game"))
        self.assertEqual(json.loads(prefs.read_bytes()), {"222": "蚀边"})
        self.assertEqual([item.read_bytes() for item in untouched], [b"keep"] * 3)
        self.assertEqual(dispatch.call_count, 2)
        safe_destroy(root)

        root, library, _ = root_library(True)
        click(library.master.nametowidget("steam_shortcuts"))
        self.assertEqual(panel(root).nametowidget("steam_games").get(0, "end"), ("蚀边 · 222",))
        self.assertEqual(dispatch.call_count, 2)
