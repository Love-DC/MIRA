"""Check received presets before consenting to import into an empty vault."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mods.preset_handoff import import_received_handoff, inspect_received_handoff
from mods.profile import Invalid
from tools.mod_creator import archive, validate


class ReceivedPresetDependencyPreflightTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.incoming = self.root / "朋友的交接"
        self.incoming.mkdir()
        self.vault = self.root / "local vault"

    def handoff(self, selected_version):
        pins = {}
        source = self.root / "source.json"
        for name, version, dependencies, filename in (
            ("maker.loom", 1, {"maker.flax": 1}, "织布.zip"),
            ("maker.flax", selected_version, {}, "亚麻.zip"),
        ):
            source.write_text(json.dumps({
                "schema": 1, "id": name, "version": version, "requires": dependencies,
                "provider": "content", "default_enabled": False,
            }), encoding="utf-8")
            payload, spec = validate(source)
            (self.incoming / filename).write_bytes(archive(payload, spec))
            pins[name] = {"version": version, "sha256": spec["sha256"], "enabled": True}
        (self.incoming / "preset.json").write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        return pins

    def contents(self):
        return {entry.name: entry.read_bytes() for entry in self.incoming.iterdir()}

    def test_rejects_the_received_wrong_dependency_even_when_all_zips_match(self):
        pins = self.handoff(selected_version=2)
        before = self.contents()
        review = inspect_received_handoff(self.incoming, self.vault)
        self.assertEqual(review["pins"], pins)
        self.assertEqual(review["matches"], {"maker.loom": ["织布.zip"], "maker.flax": ["亚麻.zip"]})
        self.assertEqual(review["issues"], [("交接预设依赖版本不符",
                                             "maker.loom 需要 maker.flax 版本 1，预设选择版本 2")])
        self.assertFalse(self.vault.exists())
        self.vault.mkdir(mode=0o700)
        with self.assertRaisesRegex(Invalid, "重新检查"):
            import_received_handoff(self.incoming, self.vault, review, confirmed=True)
        self.assertEqual(list(self.vault.iterdir()), [])
        self.assertEqual(self.contents(), before)

    def test_exact_dependency_previews_then_imports_only_after_consent(self):
        pins = self.handoff(selected_version=1)
        before = self.contents()
        review = inspect_received_handoff(self.incoming, self.vault)
        self.assertEqual(review["issues"], [])
        self.assertFalse(self.vault.exists())
        self.vault.mkdir(mode=0o700)
        with self.assertRaisesRegex(Invalid, "尚未确认"):
            import_received_handoff(self.incoming, self.vault, review)
        self.assertEqual(list(self.vault.iterdir()), [])
        self.assertEqual(import_received_handoff(self.incoming, self.vault, review, confirmed=True), 2)
        self.assertEqual({f.name for f in self.vault.iterdir()}, {pin["sha256"] + ".json" for pin in pins.values()})
        self.assertEqual(self.contents(), before)
