"""Run-scoped private draft Release transport. Never uses Actions artifacts.

The manifest is uploaded LAST: its presence commits a complete asset pair.
Only an explicitly test-only vendor archive may contain a disposable private key.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tempfile
import time
import zipfile

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,70}$")
TAG = re.compile(r"^ci-(?:probe|scratch)-[0-9]+-[0-9]+$")


def gh(*args, timeout=120, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, timeout=timeout)
    if check and r.returncode:
        # Do not print signed download URLs, response bodies, or environment values.
        raise RuntimeError(f"GitHub operation {args[0]} failed (exit {r.returncode})")
    return r


class Relay:
    def __init__(self, repo=None, tag=None):
        self.repo = repo or os.environ["GITHUB_REPOSITORY"]
        self.tag = tag or os.environ["RELAY_TAG"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", self.repo) or not TAG.fullmatch(self.tag):
            raise ValueError("Invalid repository or run-scoped relay tag")
        self.run, self.attempt = self.tag.rsplit("-", 2)[1:]

    def metadata(self):
        # The tag endpoint returns 404 for an unpublished draft. List includes
        # drafts for push-capable callers; select only this exact run tag.
        r = gh("api", "--paginate", "--slurp", f"repos/{self.repo}/releases?per_page=100")
        for page in json.loads(r.stdout):
            for d in page:
                if d.get("tag_name") == self.tag:
                    if not d.get("draft"):
                        raise RuntimeError("Relay is not the expected private draft")
                    return d
        return None

    def create(self):
        info = json.loads(gh("api", f"repos/{self.repo}").stdout)
        if not info.get("private"):
            raise RuntimeError("Refuse relay creation in a public repository")
        if self.metadata() is not None:
            raise RuntimeError("Refuse to reuse a relay tag")
        sha = os.environ["GITHUB_SHA"]
        gh("release", "create", self.tag, "-R", self.repo, "--draft", "--latest=false",
           "--target", sha, "--title", self.tag,
           "--notes", f"SPM disposable relay; run={self.run}; attempt={self.attempt}; sha={sha}")
        print(f"RELAY_CREATED {self.tag}", flush=True)

    def put(self, name, source, test_only=False):
        if not NAME.fullmatch(name):
            raise ValueError("Invalid asset name")
        if test_only and name != "vendor":
            raise ValueError("Test-key permission is restricted to vendor")
        meta = self.metadata()
        if meta is None:
            raise RuntimeError("Relay release missing")
        present = {a["name"] for a in meta["assets"]}
        if {name + ".zip", name + ".manifest.json"} & present:
            raise RuntimeError("Refuse asset overwrite; use a new run attempt")
        source = Path(source)
        if not source.exists():
            raise FileNotFoundError(source)
        files = sorted(p for p in source.rglob("*") if p.is_file()) if source.is_dir() else [source]
        if not files:
            raise ValueError("Empty asset source")
        with tempfile.TemporaryDirectory(prefix="spm_upload_") as d:
            archive = Path(d) / (name + ".zip")
            members = []
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                for p in files:
                    if p.is_symlink() or (source.is_dir() and source.resolve() not in p.resolve().parents):
                        raise ValueError("Symlink or out-of-tree file")
                    private = p.suffix.lower() in (".pem", ".key") or "ed25519" in p.name.lower()
                    if private and not test_only:
                        raise ValueError("Private key prohibited in this asset")
                    if not test_only and p.stat().st_size < 3_000_000 and b"-----BEGIN PRIVATE KEY-----" in p.read_bytes():
                        raise ValueError("Private-key content prohibited")
                    rel = p.relative_to(source).as_posix() if source.is_dir() else p.name
                    z.write(p, rel)
                    members.append(rel)
            if archive.stat().st_size >= 2 * 1024**3:
                raise ValueError("Release asset exceeds supported file size")
            manifest = {"schema": 1, "tag": self.tag, "name": name, "test_only": test_only,
                        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "members": members}
            mp = Path(d) / (name + ".manifest.json")
            mp.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            # No --clobber: partial upload causes an explicit failure, never destroys evidence.
            gh("release", "upload", self.tag, str(archive), "-R", self.repo, timeout=240)
            gh("release", "upload", self.tag, str(mp), "-R", self.repo)
        print(f"RELAY_UPLOADED {name}", flush=True)

    def get(self, name, destination, timeout=720, poll=30):
        if not NAME.fullmatch(name):
            raise ValueError("Invalid asset name")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            meta = self.metadata()
            names = {a["name"] for a in meta["assets"]} if meta else set()
            if {name + ".zip", name + ".manifest.json"} <= names:
                with tempfile.TemporaryDirectory(prefix="spm_download_") as d:
                    gh("release", "download", self.tag, "-R", self.repo, "--pattern", name + ".zip",
                       "--pattern", name + ".manifest.json", "--dir", d, timeout=120)
                    mp = json.loads((Path(d) / (name + ".manifest.json")).read_text(encoding="utf-8"))
                    if mp.get("schema") != 1 or mp.get("tag") != self.tag or mp.get("name") != name:
                        raise ValueError("Manifest identity mismatch")
                    self.extract(Path(d) / (name + ".zip"), mp, Path(destination))
                print(f"RELAY_DOWNLOADED {name}", flush=True)
                return True
            time.sleep(min(poll, max(0, deadline - time.monotonic())))
        raise TimeoutError(f"Relay asset {name} missing after {timeout}s")

    @staticmethod
    def extract(archive, manifest, dest):
        if hashlib.sha256(archive.read_bytes()).hexdigest() != manifest.get("sha256"):
            raise ValueError("Archive SHA-256 mismatch")
        with zipfile.ZipFile(archive) as z:
            if z.testzip() or sorted(z.namelist()) != sorted(manifest["members"]):
                raise ValueError("Archive member list or CRC mismatch")
            paths = []
            for m in z.infolist():
                p = PurePosixPath(m.filename)
                if (p.is_absolute() or ".." in p.parts or "\\" in m.filename or ":" in m.filename
                        or stat.S_ISLNK(m.external_attr >> 16)):
                    raise ValueError("Unsafe archive path")
                target = dest / Path(*p.parts)
                if not target.resolve().is_relative_to(dest.resolve()):
                    raise ValueError("Archive path escapes destination")
                if target.exists():
                    raise ValueError("Refuse to overwrite an existing destination file")
                paths.append((m, target))
            # Validate ALL paths before writing anything.
            for m, target in paths:
                if m.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(m) as src, target.open("xb") as dst:
                        import shutil
                        shutil.copyfileobj(src, dst)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("operation", choices=["create", "put", "get"])
    p.add_argument("name", nargs="?")
    p.add_argument("path", nargs="?")
    p.add_argument("--test-only", action="store_true")
    a = p.parse_args()
    r = Relay()
    if a.operation == "create":
        r.create()
    elif a.operation == "put":
        r.put(a.name, a.path, a.test_only)
    else:
        r.get(a.name, a.path)


if __name__ == "__main__":
    main()
