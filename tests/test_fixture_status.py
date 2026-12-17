from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.app import main
from platform_core.fixture_install import FixtureStore, fixture_prefix
from platform_core.fixture_status import fixture_status


class FixtureStatusTests(unittest.TestCase):
    def test_cli_before_install_creates_nothing_and_never_loads_catalog(self):
        with TemporaryDirectory() as work:
            location = Path(work) / "absent" / "fixture"
            with patch("desktop.fixture_ui.default_store", return_value=location), patch(
                "desktop.app.load_trusted_catalog"
            ) as catalog, redirect_stdout(io.StringIO()) as output:
                main(["--fixture-status", "--feed", "https://example.invalid"])
            self.assertEqual(json.loads(output.getvalue()), {
                "app_id": "platform-check", "current": None, "previous": None
            })
            self.assertEqual(list(Path(work).iterdir()), [])
            catalog.assert_not_called()

    def test_status_reports_recorded_current_and_previous_and_detects_damage(self):
        with TemporaryDirectory() as work:
            outer = Path(work)
            root = outer / "profile"
            a, b = outer / "fixture-a", outer / "fixture-b"
            a.write_bytes(b"A")
            b.write_bytes(b"B")
            with patch("platform_core.fixture_install.platform.system", return_value="Windows"), patch(
                "platform_core.fixture_install.platform.machine", return_value="AMD64"
            ), patch("platform_core.fixture_install.PINS", {"Windows": {
                "A": sha256(b"A").hexdigest(), "B": sha256(b"B").hexdigest()
            }}):
                store = FixtureStore(root)
                store.install("A", a)
                store.install("B", b)
                (root / f"{fixture_prefix()}-A.bin").write_bytes(b"bad")
                marker = root / "unrelated-save.txt"
                marker.write_bytes(b"keep")
                originals = {p.name: p.read_bytes() for p in root.iterdir()}
                state = fixture_status(root)
                self.assertEqual(state["current"], {"slot":"B", "version":"0.2.0", "verified":True})
                self.assertEqual(state["previous"], {"slot":"A", "version":"0.1.0", "verified":False})
                self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, originals)
