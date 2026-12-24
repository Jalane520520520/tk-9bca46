import hashlib
import importlib.util
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "spm_release_assets", ROOT / "ci/release_assets.py"
)
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)


class ReleaseAssetsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.r = relay.Relay("owner/private", "ci-probe-123-1")

    def archive(self, members):
        p = self.root / "asset.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, content in members:
                z.writestr(name, content)
        return p, {
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "members": [name for name, _ in members],
        }

    def test_tag_is_run_scoped(self):
        for bad in ("latest", "../x", "ci-probe-123", "ci-scratch-1-2/../a"):
            with self.assertRaises(ValueError):
                relay.Relay("owner/private", bad)

    def test_valid_archive_extracts(self):
        p, m = self.archive([("a/b.bin", b"123")])
        relay.Relay.extract(p, m, self.root / "out")
        self.assertEqual((self.root / "out/a/b.bin").read_bytes(), b"123")

    def test_sha_mismatch_writes_nothing(self):
        p, m = self.archive([("good", b"123")])
        m["sha256"] = "bad"
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            relay.Relay.extract(p, m, self.root / "out")
        self.assertFalse((self.root / "out").exists())

    def test_member_mismatch_writes_nothing(self):
        p, m = self.archive([("good", b"123")])
        m["members"] = []
        with self.assertRaisesRegex(ValueError, "member list"):
            relay.Relay.extract(p, m, self.root / "out")

    def test_unsafe_paths_reject_entire_archive(self):
        for bad in ("../escape", "/absolute", "C:/absolute", r"a\..\escape"):
            p, m = self.archive([("good", b"1"), (bad, b"2")])
            with self.assertRaises(ValueError):
                relay.Relay.extract(p, m, self.root / "out")
            self.assertFalse((self.root / "out").exists())

    def test_existing_destination_not_overwritten(self):
        dest = self.root / "out"
        dest.mkdir()
        (dest / "good").write_text("original")
        p, m = self.archive([("good", b"new")])
        with self.assertRaisesRegex(ValueError, "overwrite"):
            relay.Relay.extract(p, m, dest)
        self.assertEqual((dest / "good").read_text(), "original")

    def test_symlink_rejected(self):
        p = self.root / "symlink.zip"
        with zipfile.ZipFile(p, "w") as z:
            i = zipfile.ZipInfo("link")
            i.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(i, "../escape")
        with self.assertRaises(ValueError):
            relay.Relay.extract(
                p,
                {
                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "members": ["link"],
                },
                self.root / "out",
            )

    def test_zero_timeout_is_explicit_failure(self):
        with self.assertRaises(TimeoutError):
            self.r.get("absent", self.root / "out", timeout=0)

    def test_draft_required(self):
        response = type(
            "R",
            (),
            {
                "returncode": 0,
                "stdout": json.dumps(
                    [[{"draft": False, "tag_name": self.r.tag}]]
                ).encode(),
            },
        )()
        with (
            patch.object(relay, "gh", return_value=response),
            self.assertRaises(RuntimeError),
        ):
            self.r.metadata()

    def test_draft_found_through_list_not_tag_endpoint(self):
        draft = {"draft": True, "tag_name": self.r.tag, "id": 123, "assets": []}
        response = type(
            "R",
            (),
            {"returncode": 0, "stdout": json.dumps([[], [draft]]).encode()},
        )()
        with patch.object(relay, "gh", return_value=response) as call:
            self.assertEqual(self.r.metadata(), draft)
            self.assertNotIn("/tags/", str(call.call_args))
            self.assertIn("--slurp", call.call_args.args)

    def test_missing_draft_returns_none(self):
        response = type("R", (), {"returncode": 0, "stdout": b"[[]]"})()
        with patch.object(relay, "gh", return_value=response):
            self.assertIsNone(self.r.metadata())

    def test_public_repo_creation_refused(self):
        response = type(
            "R", (), {"returncode": 0, "stdout": b'{"private":false}'}
        )()
        with (
            patch.object(relay, "gh", return_value=response),
            self.assertRaisesRegex(RuntimeError, "public"),
        ):
            self.r.create()

    def test_duplicate_asset_refused(self):
        with (
            patch.object(
                self.r,
                "metadata",
                return_value={"assets": [{"name": "app.zip"}]},
            ),
            self.assertRaisesRegex(RuntimeError, "overwrite"),
        ):
            self.r.put("app", self.root)

    def test_release_cannot_contain_key(self):
        p = self.root / "key.pem"
        p.write_text("never upload")
        with (
            patch.object(self.r, "metadata", return_value={"assets": []}),
            self.assertRaisesRegex(ValueError, "Private key"),
        ):
            self.r.put("release-tool", p)

    def test_only_vendor_accepts_test_key(self):
        with self.assertRaises(ValueError):
            self.r.put("release-app", self.root, test_only=True)


if __name__ == "__main__":
    unittest.main()
