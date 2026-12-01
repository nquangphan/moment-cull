"""Explicit, verified model installation. Inference never fetches artifacts."""
import hashlib
import json
import os
import ssl
import tempfile
import urllib.request

import certifi
from pathlib import Path

MANIFEST = Path(os.environ.get("MOMENTCULL_MANIFEST",
                              Path(__file__).resolve().parents[1] / "models" / "manifest.json"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class ModelStore:
    def __init__(self, directory):
        self.directory = directory
        self.entries = {entry["id"]: entry for entry in json.loads(MANIFEST.read_text())["models"]}
        self.verified = {}

    def path(self, name):
        return self.directory / name

    def check(self, name, force=False):
        folder = self.path(name)
        for artifact in self.entries[name]["files"]:
            file = folder / artifact["name"]
            try:
                st = file.stat()
                key = (st.st_ino, st.st_size, st.st_mtime_ns)
                cache = self.verified.get(file)
                if force or cache is None or cache[0] != key:
                    cache = (key, digest(file) == artifact["sha256"])
                    self.verified[file] = cache
                if not cache[1]:
                    return False
            except OSError:
                return False
        return True

    def list(self, force=False):
        return [dict(model, installed=self.check(model["id"], force)) for model in self.entries.values()]

    def install(self, name, progress, checkpoint):
        if name not in self.entries:
            raise ValueError("Unknown model")
        folder = self.path(name)
        folder.mkdir(parents=True, exist_ok=True)
        total = sum(item["bytes"] for item in self.entries[name]["files"])
        current = 0
        for artifact in self.entries[name]["files"]:
            target = folder / artifact["name"]
            checkpoint()
            if target.exists() and digest(target) == artifact["sha256"]:
                current += artifact["bytes"]
                progress(current, total)
                continue
            fd,temporary=tempfile.mkstemp(prefix=target.name+".",suffix=".part",dir=folder)
            os.close(fd)
            partial=Path(temporary)
            try:
                with urllib.request.urlopen(artifact["url"], timeout=30, context=ssl.create_default_context(cafile=certifi.where())) as response, partial.open("wb") as output:
                    while block := response.read(256 * 1024):
                        checkpoint()
                        output.write(block)
                        current += len(block)
                        if current > total:
                            raise ValueError("Download exceeded the pinned size")
                        progress(current, total)
                if partial.stat().st_size != artifact["bytes"] or digest(partial) != artifact["sha256"]:
                    raise ValueError("Download size or SHA-256 did not match the manifest")
                os.replace(partial, target)
            finally:
                partial.unlink(missing_ok=True)
        return self.check(name, force=True)
