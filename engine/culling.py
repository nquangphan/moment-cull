"""Measure photo defects and rank eligible originals using independent cached signals."""
import cv2
import numpy as np

from engine.sharpness import crop

CRITERIA = {
    "global_defocus": 50, "subject_defocus": 50, "eye_defocus": 50,
    "camera_shake": 50, "subject_motion": 50, "eyes_closed": 50, "suspected_blink": 50,
}
WEIGHTS = dict(eyes=25, subject=20, global_sharpness=10, openness=15, smile=15, aesthetic=15)
DEFAULTS = dict(criteria=CRITERIA, ranking_weights=WEIGHTS, prefer_smile=True)


SIZE = 96
FFT_WINDOW = np.outer(np.hanning(SIZE),np.hanning(SIZE))
FY, FX = np.mgrid[-48:48, -48:48]
SHELL = (FX*FX + FY*FY >= 64) & (FX*FX + FY*FY < 900)
SPECTRAL_DIRECTIONS = np.exp(2j*np.arctan2(FY[SHELL],FX[SHELL]))


def direction(region):
    """Compare edge orientation and spectral anisotropy in a textured region."""
    if min(region.shape) < 32:
        return None
    image = cv2.resize(region, (SIZE, SIZE), interpolation=cv2.INTER_AREA).astype(np.float32)
    dx = cv2.Sobel(image, cv2.CV_32F, 1, 0)
    dy = cv2.Sobel(image, cv2.CV_32F, 0, 1)
    strength = dx*dx + dy*dy
    if float(np.mean(strength)) < 70:
        return None
    angles = np.arctan2(dy, dx)
    edge = np.sum(strength*np.exp(2j*angles)) / strength.sum()
    fft = np.abs(np.fft.fftshift(np.fft.fft2((image-image.mean())*FFT_WINDOW)))**2
    power = fft[SHELL]
    if power.sum() <= 0:
        return None
    spectrum = np.sum(power*SPECTRAL_DIRECTIONS) / power.sum()
    return (edge + spectrum) / 2


def measure(pixels, features, faces, subject, face_ready):
    def signal(score, confidence):
        return dict(score=round(float(np.clip(score, 0, 100)), 2), confidence=round(float(confidence), 2))

    main = faces[0] if faces else None
    ambiguous = bool(main and len(faces)>1 and faces[1]["priority"] > .72*main["priority"])
    signals = dict.fromkeys(CRITERIA)
    scale = min(1,640/max(pixels.shape))
    small = cv2.resize(pixels,(max(1,round(pixels.shape[1]*scale)),max(1,round(pixels.shape[0]*scale))),
                       interpolation=cv2.INTER_AREA)
    laplacian = float(cv2.Laplacian(small,cv2.CV_32F).var())
    for code, key in (("global_defocus","global"), ("subject_defocus","subject"), ("eye_defocus","eyes")):
        if feature := features.get(key):
            confidence = .88 if feature["edge_fraction"] >= .08 and feature["light"] >= 30 else .55
            if ambiguous and key != "global":
                confidence *= .75
            score = 100-feature["score"]
            if key == "global":
                subject_sharp = max(features.get(region,{}).get("score",0) for region in ("eyes","subject"))
                if subject_sharp > 65:
                    signals[code] = signal(min(45,score),.86)
                    continue
                if min(small.shape)<32 or feature["edge_fraction"]<.045:
                    continue
                laplacian_softness = 70+24*np.log(48/max(1,laplacian))
                score = max(score,laplacian_softness)
                if feature["light"]>=30 and feature["edge_fraction"]>=.10:
                    confidence = .84 if laplacian<30 and feature["score"]<50 else min(confidence,.73)
                else:
                    confidence = min(confidence,.60)
            signals[code] = signal(score,confidence)
    tiles = [direction(tile) for strip in np.array_split(pixels,3) for tile in np.array_split(strip,3,axis=1)]
    textured = [value for value in tiles if value is not None]
    if len(textured) >= 3:
        coherent = abs(np.mean(textured))
        global_softness = max(0, 65-features["global"]["score"])
        signals["camera_shake"] = signal(85*coherent+global_softness, .76 if len(textured)>=5 and global_softness>12 and subject else .55)
    if subject and (local := direction(crop(pixels,subject))) is not None and textured:
        outside = [value for index,value in enumerate(tiles)
            if value is not None and not (subject[0] <= (index%3+.5)/3 <= subject[2] and
                                          subject[1] <= (index//3+.5)/3 <= subject[3])]
        background = abs(np.mean(outside)) if outside else 0
        softness = max(0, 65-features["subject"]["score"])
        signals["subject_motion"] = signal(max(0,abs(local)-background)*90+softness, .69 if outside else .50)
    eyes = [e for e in main["eyes"] if e["reliable"]] if main else []
    openness = None
    if eyes:
        confidence = main["confidence"] * (.7 if ambiguous or len(eyes)==1 else 1)
        openness = float(np.mean([e["openness"] for e in eyes]))
        signals["eyes_closed"] = signal(max(e["closure"] for e in eyes), min(.71,confidence))
        signals["suspected_blink"] = signal(max(e["blink"]*100 for e in eyes), min(.65,confidence))
    return dict(signals=signals, face_ready=face_ready, ambiguous=ambiguous,
                eye_uncertain=bool(main and len(eyes)<2), openness=openness,
                smile=main["smile"] if main else None)


def verdict(data, settings, adjacent_open=False, shutter=None):
    if not data:
        return None, []
    enabled = settings["criteria"]
    face_enabled = any(enabled[key] is not None for key in ("eye_defocus", "eyes_closed", "suspected_blink"))
    review = ((face_enabled and (not data["face_ready"] or data["eye_uncertain"] or data["ambiguous"]))
              or (enabled["global_defocus"] is not None and data["signals"]["global_defocus"] is None))
    issues = []
    for code, evidence in data["signals"].items():
        sensitivity = enabled[code]
        if sensitivity is None or evidence is None:
            continue
        confidence = evidence["confidence"]
        if code in ("eyes_closed", "suspected_blink") and adjacent_open:
            confidence = min(.90, confidence + .20)
        if code in ("camera_shake", "subject_motion") and shutter and shutter >= 1/40:
            confidence = min(.83, confidence + .07) if code=="camera_shake" else min(.76, confidence+.07)
        cutoff = 62 - .18*sensitivity if code=="suspected_blink" else 82 - .26*sensitivity
        if evidence["score"] >= cutoff:
            issues.append(dict(code=code, score=evidence["score"], confidence=round(confidence,2),
                               status="bad" if confidence>=.81 else "review"))
    if any(issue["status"]=="bad" for issue in issues):
        return "bad", issues
    return ("review" if issues or review else "good"), issues


def ranking(photo, settings):
    f = photo["features"]
    bad = photo.get("bad_data") or {}
    values = {key: f.get(key,{}).get("score") for key in ("eyes","subject")}
    values.update(global_sharpness=f.get("global",{}).get("score"), openness=bad.get("openness"),
                  smile=bad.get("smile") if settings["prefer_smile"] else None, aesthetic=photo["aesthetic"])
    weights = settings["ranking_weights"]
    used = {key: value for key,value in values.items() if value is not None and weights[key] > 0}
    total = sum(weights[key] for key in used)
    score = round(sum(weights[key]*value for key,value in used.items()) / total, 2) if total else None
    return score, used


def order(photo):
    score = photo["ranking_score"]
    return ({"good": 0, "review": 1, None: 2, "bad": 3}[photo["bad_status"]],
            score is None, -(score or 0), photo["capture_time"] is None,
            photo["capture_time"] or 0, photo["id"])
