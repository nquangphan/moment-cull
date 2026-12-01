import math

import cv2
import numpy as np

cv2.setNumThreads(1)

PIPELINE = "smart-culling-3"
WEIGHTS = {"eyes": .4, "face": .3, "subject": .2, "global": .1}
HIGH_CONFIDENCE = .71
BLUR_REASONS = {"eye_blur", "face_blur", "motion_suspected", "missed_focus_suspected"}
SHARP_FALLBACK_BLOCKERS = BLUR_REASONS | {"multiple_subjects", "low_resolution"}


def gray(image):
    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)


def metrics(pixels):
    if min(pixels.shape) < 24:
        return dict(score=0, light=float(np.mean(pixels)), edge_fraction=0, motion=0, noise=0)
    side = max(pixels.shape)
    if side > 1200:
        pixels = cv2.resize(pixels, None, fx=1200 / side, fy=1200 / side, interpolation=cv2.INTER_AREA)
    smoothed = cv2.GaussianBlur(pixels, (3, 3), .6)
    residual = np.abs(pixels.astype(np.float32) - smoothed)
    noise = float(np.median(residual))
    values = []
    for scale in (1, .65):
        scaled = cv2.resize(smoothed, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        dx = cv2.Sobel(scaled, cv2.CV_32F, 1, 0)
        dy = cv2.Sobel(scaled, cv2.CV_32F, 0, 1)
        grad = cv2.magnitude(dx, dy)
        edges = grad > max(17., 7 * noise)
        edge_fraction = float(edges.mean())
        if not edges.any():
            values.append((0., 0., 0.))
            continue
        lap = cv2.Laplacian(scaled, cv2.CV_32F)
        spread = np.percentile(np.abs(lap[edges]), 65) / max(12, np.percentile(grad[edges], 65))
        focus = .55 * np.log1p(np.var(lap) / (1 + noise ** 2)) / 6 + .45 * min(spread / .34, 1)
        angle = np.arctan2(dy[edges], dx[edges])
        direction = float(abs(np.mean(np.exp(2j * angle))))
        values.append((float(np.clip(focus * 100, 0, 100)), edge_fraction, direction))
    score, edges, motion = np.mean(values, axis=0)
    return dict(score=float(score), light=float(np.mean(pixels)), edge_fraction=float(edges),
                motion=float(motion), noise=noise)


def crop(pixels, box):
    h, w = pixels.shape[:2]
    x, y, right, bottom = box
    return pixels[int(y*h):max(int(y*h)+1, int(bottom*h)), int(x*w):max(int(x*w)+1, int(right*w))]


def classify(score, confidence, sensitivity, state="ready", context_delta=0, reasons=()):
    if state != "ready":
        return state
    if score is None:
        return "review"
    adjusted = score + context_delta
    if confidence >= HIGH_CONFIDENCE:
        if score < 18 + sensitivity * .32:
            return "blurry"
        if score >= 55 and adjusted >= 55 + sensitivity * .14:
            return "sharp"
    # Let strong detail clear review even when subject confidence is modest.
    sharp_floor = max(58, 55 + sensitivity * .05)
    if confidence >= .45 and min(score, adjusted) >= sharp_floor and SHARP_FALLBACK_BLOCKERS.isdisjoint(reasons):
        return "sharp"
    return "review" if BLUR_REASONS.isdisjoint(reasons) else "possible_blur"


def combine(features):
    visible = {name: value for name, value in features.items() if name in WEIGHTS and value is not None}
    return sum(WEIGHTS[key] * m["score"] for key, m in visible.items()) / sum(WEIGHTS[key] for key in visible)
