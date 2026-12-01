import hashlib
import io
import os
import subprocess
from pathlib import Path

import rawpy
from PIL import Image, ImageCms, ImageOps

from engine.metadata import RAW

DECODER_VERSION = "image-2"


def decode(path, preview=False, orientation=1):
    suffix=Path(path).suffix.lower()
    if suffix in {".heic",".heif"}:
        helper=Path(os.environ.get("MOMENTCULL_HEIF_DECODER",str(Path(__file__).resolve().parents[2]/".build/momentcull-heif")))
        data=subprocess.run([str(helper),os.fspath(path),"640" if preview else "full"],capture_output=True,timeout=90)
        if data.returncode:
            raise OSError(data.stderr.decode(errors="replace").strip() or "ImageIO could not decode this HEIF file")
        with Image.open(io.BytesIO(data.stdout)) as image:
            return color(image), "macOS ImageIO HEIF"
    if suffix in RAW:
        with rawpy.imread(os.fspath(path)) as raw:
            if preview:
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        with Image.open(io.BytesIO(thumb.data)) as image:
                            result = ImageOps.exif_transpose(image)
                            if not image.getexif().get(274) and orientation != 1:
                                result = orient(result, orientation)
                            return color(result), "RAW embedded preview"
                    return color(orient(Image.fromarray(thumb.data), orientation)), "RAW embedded preview"
                except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError, OSError):
                    pass
            rgb = raw.postprocess(use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB)
            return Image.fromarray(rgb), "LibRaw full sRGB"
    with Image.open(path) as image:
        return color(ImageOps.exif_transpose(image)), image.format


def orient(image, orientation):
    transforms = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
                  4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
                  6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
                  8: Image.Transpose.ROTATE_90}
    return image.transpose(transforms[orientation]) if orientation in transforms else image


def color(image):
    profile = image.info.get("icc_profile")
    if profile:
        try:
            return ImageCms.profileToProfile(image, io.BytesIO(profile), ImageCms.createProfile("sRGB"),
                                             outputMode="RGB")
        except (OSError, ImageCms.PyCMSError):
            pass
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        return Image.alpha_composite(Image.new("RGBA", image.size, "#202329"), rgba).convert("RGB")
    return image.convert("RGB")


def cache_key(file_identity, variant):
    return hashlib.sha256(repr((file_identity, variant, DECODER_VERSION)).encode()).hexdigest()


def save(image, destination, limit=640):
    result = image.copy()
    if limit:
        result.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    result.save(buffer, format="JPEG", quality=88 if limit else 95, optimize=bool(limit))
    os.makedirs(destination.parent, exist_ok=True)
    temporary = destination.with_suffix(f".{os.getpid()}.{id(buffer)}.part")
    try:
        temporary.write_bytes(buffer.getvalue())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return result.size
