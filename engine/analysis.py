import threading

from engine.culling import measure
from engine.face_detection import FaceModel
from engine.quality_assessment import NimaModel
from engine.sharpness import PIPELINE, combine, crop, gray, metrics
from engine.similarity import EmbeddingModel, perceptual_hash


class Analyzer:
    def __init__(self, store):
        self.lock = threading.RLock()
        self.store = store
        self.models = {}

    def revisions(self, aesthetic):
        return "|".join(f"{name}={model['revision'] if self.store.check(name) else 'missing'}"
                        for name, model in self.store.entries.items() if name != "aesthetic" or aesthetic)

    def model(self, name, constructor):
        if name not in self.models:
            self.models[name] = constructor()
        return self.models[name]

    def analyze(self, image, source, aesthetic=False, embedding=None, defer_embedding=False):
        with self.lock:
            return self._analyze(image, source, aesthetic, embedding, defer_embedding)

    def _analyze(self, image, source, aesthetic, embedding=None, defer_embedding=False):
        w, h = image.size
        pixels = gray(image)
        features = {"global": metrics(pixels), "decode_source": source}
        reasons = []
        faces, vector, quality, rating = [], None, None, None
        ready = all(self.store.check(name) for name in ("face", "dino", "quality"))
        if self.store.check("face"):
            face_model = self.model("face", lambda: FaceModel(self.store.path("face") / "face_landmarker.task"))
            faces = face_model.analyze(image)
        confidence = .46
        subject = None
        if faces:
            for face in faces:
                face["metrics"] = metrics(crop(pixels, face["box"]))
                for eye in face["eyes"]:
                    region = crop(pixels, eye["box"])
                    if eye["reliable"] and not eye["closed"] and min(region.shape) >= 24:
                        eye["metrics"] = metrics(region)
            main = faces[0]
            ambiguous = len(faces) > 1 and faces[1]["area"] > .63 * main["area"]
            reliable_eyes = [eye["metrics"] for eye in main["eyes"] if eye.get("metrics")]
            features["face"] = main["metrics"]
            x1,y1,x2,y2 = main["box"]
            subject = [max(0,x1-.12), max(0,y1-.07), min(1,x2+.12), min(1,y2+.16)]
            features["subject"] = metrics(crop(pixels, subject))
            if reliable_eyes:
                features["eyes"] = {key: sum(eye[key] for eye in reliable_eyes) / len(reliable_eyes)
                                    for key in reliable_eyes[0]}
            confidence = .84 if len(reliable_eyes) == 2 and not ambiguous else .64
            if ambiguous:
                reasons.append("multiple_subjects")
            if features.get("eyes", {}).get("score", 100) < 39:
                reasons.append("eye_blur")
            if main["metrics"]["score"] < 40:
                reasons.append("face_blur")
            if any(eye["closed"] for face in faces for eye in face["eyes"] if eye["reliable"]):
                reasons.append("eyes_closed")
        else:
            # A prominent central detail region can support review. Global blur alone cannot classify it.
            grid = [(x/6, y/6, (x+2)/6, (y+2)/6) for x in range(1,4) for y in range(1,4)]
            details = sorted(((metrics(crop(pixels, box)), box) for box in grid),
                             key=lambda pair: pair[0]["edge_fraction"], reverse=True)
            if details[0][0]["edge_fraction"] >= .16 and details[0][0]["edge_fraction"] > details[-1][0]["edge_fraction"] * 2:
                features["subject"], subject = details[0]
                confidence = .72 if features["subject"]["score"] >= 58 else .56
            else:
                reasons.append("no_reliable_subject")
        score = combine(features)
        target = features.get("eyes", features.get("face", features.get("subject", features["global"])))
        if target["motion"] > .65 and target["score"] < 48:
            reasons.append("motion_suspected")
        if faces and features["global"]["score"] - target["score"] > 18:
            reasons.append("missed_focus_suspected")
        if min(w,h) < 480:
            confidence *= .64
            reasons.append("low_resolution")
        if target["light"] < 30 or target["noise"] > 6 or target["edge_fraction"] < .045:
            confidence *= .75
        if confidence < .71:
            reasons.append("low_confidence")
        if self.store.check("quality") and (score < 72 or confidence < .71):
            quality = self.model("quality", lambda: NimaModel(next(self.store.path("quality").glob("*.hdf5")))).evaluate(image)
            if quality < 3.1 and score >= 42:
                confidence *= .9
        if embedding is not None:
            vector = embedding
            features["embedding_preprocessing"]="visual-2"
        elif not defer_embedding and self.store.check("dino"):
            encoder=self.model("dino",lambda:EmbeddingModel(self.store.path("dino")))
            vector=encoder.encode(image)
            features["embedding_device"]=encoder.device
            features["embedding_preprocessing"]="visual-2"
        if aesthetic and self.store.check("aesthetic"):
            rating = self.model("aesthetic", lambda: NimaModel(next(self.store.path("aesthetic").glob("*.hdf5")))).evaluate(image)
        if not ready or (aesthetic and not self.store.check("aesthetic")):
            reasons.append("missing_models")
        return dict(pipeline_version=PIPELINE, model_revision=self.revisions(aesthetic),
                    features=features, score=score, confidence=confidence, reasons=reasons,
                    roi=dict(faces=faces, subject=subject), embedding=vector, phash=perceptual_hash(pixels),
                    quality=quality, aesthetic=rating, bad_signals=measure(pixels, features, faces, subject, self.store.check("face")), state="ready" if ready else "unscanned")
