from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from tools.check_reviewed_windows_package import check_package, main


class ReviewedWindowsPackageTest(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.archive = self.root / "independent-review-fixture.zip"
        self.release = self.root / "release.json"
        self.approval = self.root / "review.json"
        self.files = {"fixture.exe": b"non-executable test bytes", "data/check.txt": b"reviewed support data"}
        self.write_zip()
        self.review = {
            "schema": 1, "scope": "mira-local-windows-test",
            "app_id": "independent-review-example", "channel": "preview",
            "platform": "windows", "arch": "x86_64",
            "publisher_sha256": "a" * 64, "entrypoint": "fixture.exe",
            "versions": [{"sequence": 2, "sha256": sha256(self.archive.read_bytes()).hexdigest(),
                          "sidecars": {"data/check.txt": sha256(self.files["data/check.txt"]).hexdigest()}}],
        }
        self.manifest = {
            "schema": 1, "app_id": self.review["app_id"], "channel": "preview", "sequence": 2,
            "version": "2.0", "artifacts": [{"platform": "windows", "arch": "x86_64", "kind": "zip",
                "target": f"artifacts/independent-review-example/preview/2/{self.archive.name}",
                "sha256": self.review["versions"][0]["sha256"], "size": self.archive.stat().st_size}],
        }
        self.write_manifest(self.manifest)
        self.args = dict(archive=self.archive, release=self.release, approval=self.approval,
                         approval_sha256=self.write_independent_review(self.review), sequence=2)

    def write_zip(self):
        with ZipFile(self.archive, "w") as archive:
            for name, payload in self.files.items():
                archive.writestr(ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0)), payload)

    def write_manifest(self, document):
        self.release.write_text(json.dumps(document), encoding="utf-8")

    def write_independent_review(self, document):
        raw = json.dumps(document).encode()
        self.approval.write_bytes(raw)
        # Simulates a separate authorized input in this synthetic fixture only.
        return sha256(raw).hexdigest()

    def argv(self):
        return [arg for key, value in self.args.items()
                for arg in ("--" + key.replace("_", "-"), str(value))]

    def test_cli_true_match_discloses_no_names_versions_or_hashes(self):
        snapshot = {p.name: p.read_bytes() for p in self.root.iterdir()}
        out = StringIO()
        with redirect_stdout(out), patch("subprocess.run") as process, patch("socket.socket") as network:
            main(self.argv())
        self.assertEqual(json.loads(out.getvalue()), {
            "local_bytes_match_review": True, "authenticode_checked": False,
            "tuf_checked": False, "grants_install_authorization": False,
        })
        process.assert_not_called()
        network.assert_not_called()
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, snapshot)

    def test_must_use_separately_supplied_review_hash_and_sequence(self):
        with self.assertRaisesRegex(ValueError, "independent SHA-256"):
            check_package(**dict(self.args, approval_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "no explicit local approval"):
            check_package(**dict(self.args, sequence=3))
        proposed = dict(self.review, scope="inventory-only")
        with self.assertRaisesRegex(ValueError, "explicitly local Windows test approval"):
            check_package(**dict(self.args, approval_sha256=self.write_independent_review(proposed)))

    def test_release_identifiers_and_independent_digest_must_match(self):
        for field, edit in (
            ("app_id", lambda m: m.update(app_id="different-example")),
            ("channel", lambda m: m.update(channel="stable")),
            ("sequence", lambda m: (
                m.update(sequence=4),
                m["artifacts"][0].update(target=f"artifacts/{m['app_id']}/preview/4/{self.archive.name}"),
            )),
            ("platform/arch", lambda m: m["artifacts"][0].update(platform="linux", arch="x86_64",
                kind="tar.gz", target=f"artifacts/{m['app_id']}/preview/2/not-windows.tar.gz")),
            ("wrong-target-digest", lambda m: m["artifacts"][0].update(sha256="0" * 64)),
            ("wrong-size", lambda m: m["artifacts"][0].update(size=1)),
        ):
            with self.subTest(field=field):
                variant = deepcopy(self.manifest)
                edit(variant)
                self.write_manifest(variant)
                with self.assertRaises(ValueError):
                    check_package(**self.args)

    def test_reuses_the_existing_windows_archive_read_limit(self):
        with patch("tools.check_reviewed_windows_package._MAX_ARCHIVE",
                   self.archive.stat().st_size - 1):
            with self.assertRaisesRegex(ValueError, "Windows delivery size limit"):
                check_package(**self.args)

    def test_refuses_resealed_archive_and_unreviewed_entry_or_sidecars(self):
        self.files["fixture.exe"] = b"non-executable test bytex"
        original_size = self.archive.stat().st_size
        self.write_zip()
        self.assertEqual(self.archive.stat().st_size, original_size)
        with self.assertRaises(ValueError):
            check_package(**self.args)
        self.files["fixture.exe"] = b"non-executable test bytes"
        self.write_zip()
        self.assertEqual(sha256(self.archive.read_bytes()).hexdigest(), self.review["versions"][0]["sha256"])
        for spec in (
            dict(self.review, entrypoint="different.exe"),
            dict(self.review, versions=[dict(self.review["versions"][0], sidecars={})]),
            dict(self.review, versions=[dict(self.review["versions"][0],
                 sidecars={"data/check.txt": "0" * 64})]),
        ):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                check_package(**dict(self.args, approval_sha256=self.write_independent_review(spec)))

    def test_cli_failure_never_echoes_private_inputs(self):
        out = StringIO()
        err = StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as failed:
            main(self.argv() + ["--approval-sha256", "0" * 64])
        self.assertEqual(failed.exception.code, 2)
        self.assertFalse(out.getvalue())
        self.assertNotIn(str(self.root), err.getvalue())
        self.assertNotIn(self.review["app_id"], err.getvalue())
