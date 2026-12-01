"""File identity and camera-time provenance."""
import datetime as dt
import json
import os
import re
import stat
import subprocess
from pathlib import Path
from threading import Lock

RAW = {".cr2", ".cr3", ".nef", ".arw", ".raf", ".dng", ".orf", ".rw2"}
FORMATS = RAW | {".jpeg", ".jpg", ".png", ".heic", ".heif"}
VIDEO = {".mov", ".mp4", ".m4v"}
OTHER_IMAGES = {".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif", ".jxl", ".jp2", ".crw",
                ".raw", ".rwl", ".sr2", ".srw", ".pef", ".3fr", ".iiq"}


def identity(path, root):
    path = Path(path)
    root = Path(root)
    if not path.is_absolute() or ".." in path.parts or not path.is_relative_to(root) or path.resolve(strict=True) != path:
        raise ValueError("File is outside the session root or uses a symlink")
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("Expected a regular photo")
    return dict(device=str(st.st_dev), inode=str(st.st_ino), size=st.st_size,
                mtime=st.st_mtime_ns // 1000)


def capture(tags, file_time, allow_create=False, allow_file=False):
    candidates = [("DateTimeOriginal", "SubSecTimeOriginal", "OffsetTimeOriginal")]
    if allow_create:
        candidates.append(("CreateDate", "SubSecTimeDigitized", "OffsetTimeDigitized"))
    for source, fractional, offset in candidates:
        original = str(tags.get(source, ""))
        match = re.fullmatch(r"(\d{4})[:-](\d{2})[:-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?([+-]\d\d:\d\d|Z)?", original)
        if not match:
            continue
        f = match[7] or str(tags.get(fractional) or "")
        if not f.isdigit():
            f = ""
        zone = match[8] or str(tags.get(offset) or "")
        if not re.fullmatch(r"Z|[+-]\d\d:\d\d", zone):
            zone = ""
        try:
            value = dt.datetime(*map(int, match.groups()[:6]), int(f[:6].ljust(6, "0")))
            if zone:
                value = dt.datetime.fromisoformat(value.isoformat() + zone)
            normalized = value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
            delta = normalized - dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
            micros = (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
        except ValueError:
            continue
        return dict(value=micros, source=source, original=original, offset=zone or None,
                    precision=len(f[:6]), domain="utc" if zone else "camera")
    if allow_file:
        return dict(value=file_time, source="FileModifyDate",
                    original=dt.datetime.fromtimestamp(file_time / 1e6, dt.timezone.utc).isoformat(),
                    offset="+00:00", precision=6, domain="utc")
    return dict(value=None, source="Unknown", original=None, offset=None, precision=None, domain=None)


class ExifReader:
    def __init__(self):
        self.lock = Lock()
        self.process = None

    def read(self, path):
        if any(char in str(path) for char in "\n\r"):
            raise ValueError("ExifTool cannot safely process filenames containing line breaks")
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                exe = os.environ.get("MOMENTCULL_EXIFTOOL", "exiftool")
                self.process = subprocess.Popen([exe, "-stay_open", "True", "-@", "-"],
                                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                stderr=subprocess.DEVNULL)
            p = self.process
            p.stdin.write(("-json\n-n\n-charset\nfilename=UTF8\n" + str(path) + "\n-execute\n").encode())
            p.stdin.flush()
            lines = []
            for line in iter(p.stdout.readline, b""):
                if line.strip() == b"{ready}":
                    return json.loads(b"".join(lines))[0]
                lines.append(line)
            self.process = None
            raise RuntimeError("ExifTool closed without returning metadata")
