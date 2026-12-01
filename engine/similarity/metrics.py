"""Versioned local image descriptors and an application-defined similarity scale."""
import math

import cv2
import numpy as np

import imagehash
from skimage.metrics import structural_similarity

FEATURE_VERSION = "visual-2"
ALGORITHM = "similarity-3"
FLOOR = 70
STRUCTURE_SIZE = 96
WEIGHTS = dict(structure=.64, local=.23, embedding=.09, hash=.04, face=.14, subject=.04)


def hamming(a, b):
    return (int(a, 16) ^ int(b, 16)).bit_count()


def describe_image(image):
    rgb = np.asarray(image)
    width, height = image.size
    aspect = width / height
    # Store an aspect-preserving thumbnail without artificial borders.
    scaled = cv2.resize(rgb, (max(1, round(STRUCTURE_SIZE * min(1, aspect))), max(1, round(STRUCTURE_SIZE * min(1, 1 / aspect)))),
                        interpolation=cv2.INTER_AREA)
    return str(imagehash.phash(image)), str(imagehash.dhash(image)), scaled.tobytes(), aspect


def structure_image(data, aspect):
    w = max(1, round(STRUCTURE_SIZE * min(1, aspect)))
    h = max(1, round(STRUCTURE_SIZE * min(1, 1 / aspect)))
    return np.frombuffer(data, np.uint8).reshape(h, w, 3)


def normalized_luma(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gray = cv2.GaussianBlur(gray, (0, 0), 1.2)
    return (gray - gray.mean()) * (42 / max(12, gray.std())) + 128


def structural(a, b, aspect_a, aspect_b):
    rgb_a, rgb_b = structure_image(a, aspect_a), structure_image(b, aspect_b)
    x, y = normalized_luma(rgb_a), normalized_luma(rgb_b)
    # Chroma helps distinguish low-texture photos with different subjects/colors.
    color_a = cv2.cvtColor(rgb_a, cv2.COLOR_RGB2LAB)[:, :, 1:].mean(axis=(0, 1))
    color_b = cv2.cvtColor(rgb_b, cv2.COLOR_RGB2LAB)[:, :, 1:].mean(axis=(0, 1))
    chroma = math.exp(-max(0, np.linalg.norm(color_a-color_b)-8)/65)
    aspect = chroma * math.exp(-2.8 * abs(math.log(aspect_a / aspect_b)))
    if min(x.std(), y.std()) < 1:
        luminance_gap = abs(float(rgb_a.mean())-float(rgb_b.mean()))
        # Flat content offers little evidence. Permit small compression variation.
        flat = aspect * math.exp(-max(0,luminance_gap-3)/38) * math.exp(-max(0,max(x.std(),y.std())-2)/12)
        return float(flat), float(flat)
    h, w = min(x.shape[0], y.shape[0]), min(x.shape[1], y.shape[1])
    if min(h, w) < 8:
        return 0., 0.
    x, y = (cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA) for img in (x, y))
    # Constrain alignment to small translations and require phase-correlation evidence.
    window = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), confidence = cv2.phaseCorrelate(x - x.mean(), y - y.mean(), window)
    if math.isfinite(dx) and math.isfinite(dy) and confidence >= .35:
        mx = math.ceil(abs(dx))
        my = math.ceil(abs(dy))
        margin = max(2, mx, my)
        if min(w, h)-2*margin >= 8:
            mx = my = margin
        if (abs(dx) <= w * .055 and abs(dy) <= h * .055 and abs(dx) + abs(dy) >= .8
                and min(w-2*mx, h-2*my) >= 8):
            transform = np.float32([[1, 0, -dx], [0, 1, -dy]])
            y = cv2.warpAffine(y, transform, (w, h), borderMode=cv2.BORDER_REFLECT)
            x, y = (img[my:h-my, mx:w-mx] for img in (x, y))
    blur = lambda img: cv2.GaussianBlur(img, (7, 7), 1.4)
    mx, my = blur(x), blur(y)
    vx, vy = blur(x*x)-mx*mx, blur(y*y)-my*my
    _, ssim = structural_similarity(x, y, data_range=255, win_size=7, gaussian_weights=True,
                                    sigma=1.4, use_sample_covariance=False, full=True)
    # Weight textured blocks so a flat backdrop does not dominate verification.
    weights = 1 + np.sqrt(np.maximum(0, vx+vy))
    mean = np.average(ssim, weights=weights)
    # A changed face or subject can occupy only a small fraction of the frame.
    ys = np.linspace(0, ssim.shape[0], 7, dtype=np.int32)
    xs = np.linspace(0, ssim.shape[1], 7, dtype=np.int32)
    def sum_cells(values):
        return np.add.reduceat(np.add.reduceat(values, ys[:-1], axis=0), xs[:-1], axis=1)
    cell_weights = sum_cells(weights)
    textured = cell_weights > 4*np.outer(np.diff(ys), np.diff(xs))
    cells = (sum_cells(ssim*weights) / cell_weights)[textured]
    local = np.sort(cells)[:2].mean() if cells.size else mean
    return float(np.clip(mean * aspect, 0, 1)), float(np.clip(local * aspect, 0, 1))


def box_geometry(a, b):
    center = math.dist(((a[0]+a[2])/2, (a[1]+a[3])/2), ((b[0]+b[2])/2, (b[1]+b[3])/2))
    area = lambda box: max(.00001, (box[2]-box[0])*(box[3]-box[1]))
    return math.exp(-4*center - .65*abs(math.log(area(a)/area(b))))


def face_geometry(a, b):
    box_a, box_b = a["box"], b["box"]
    score = box_geometry(box_a, box_b)
    if a.get("landmarks") and b.get("landmarks"):
        displacement = np.linalg.norm(np.asarray(a["landmarks"]) - b["landmarks"], axis=1).mean()
        score *= math.exp(-2.5 * displacement)
    else:
        for x, y in zip(a.get("eyes", []), b.get("eyes", [])):
            if x["reliable"] and y["reliable"]:
                score *= .8 + .2 * box_geometry(x["box"], y["box"])
    return score


def composition(a, b):
    faces_a, faces_b = a.get("faces", []), b.get("faces", [])
    if faces_a and faces_b:
        # Match by position and geometry rather than identifying faces.
        return min(
            min(max(face_geometry(x, y) for y in others) for x in faces)
            for faces, others in ((faces_a, faces_b), (faces_b, faces_a))
        ), None
    if not faces_a and not faces_b and a.get("subject") and b.get("subject"):
        return None, box_geometry(a["subject"], b["subject"])
    return None, None


def score_signals(signals):
    score = sum(WEIGHTS[key] * value for key, value in signals.items()) / sum(WEIGHTS[key] for key in signals)
    # Structural evidence limits how far context/hash/semantic matches can lift a score.
    score = min(score, .23 + .77 * signals["structure"], .36 + .64 * signals["local"])
    return round(min(100, max(0, score * 100)), 4)


def verify(a, b):
    overall, local = structural(a["structure"], b["structure"], a["aspect"], b["aspect"])
    signals = dict(structure=overall, local=local, hash=1-(
        hamming(a["phash"], b["phash"])+hamming(a["dhash"], b["dhash"]))/128)
    if a["embedding"] and b["embedding"]:
        cosine = float(np.dot(np.frombuffer(a["embedding"], "<f4"), np.frombuffer(b["embedding"], "<f4")))
        signals["embedding"] = float(np.clip((cosine-.35)/.65, 0, 1))
    face, subject = composition(a["roi"], b["roi"])
    if face is not None:
        signals["face"] = face
    if subject is not None:
        signals["subject"] = subject
    return score_signals(signals), signals | ({"cosine": cosine} if a["embedding"] and b["embedding"] else {})
