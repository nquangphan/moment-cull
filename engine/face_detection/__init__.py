import math

import numpy as np

EYE_LEFT = [33, 160, 158, 133, 153, 144]
EYE_RIGHT = [362, 385, 387, 263, 373, 380]


class FaceModel:
    def __init__(self, path):
        import mediapipe as mp
        self.mp = mp
        vision = mp.tasks.vision
        self.model = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.IMAGE, num_faces=8,
            min_face_detection_confidence=.6, min_face_presence_confidence=.65,
            output_face_blendshapes=True))

    def analyze(self, image):
        scaled = image.copy()
        scaled.thumbnail((1400, 1400))
        data = np.asarray(scaled)
        result = self.model.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=data))
        h, w = data.shape[:2]
        detections = []
        for i, landmarks in enumerate(result.face_landmarks):
            def bounds(points, minimum_pad=0):
                xs, ys = zip(*[(p.x, p.y) for p in points])
                padx = max(minimum_pad * (max(xs) - min(xs)), .002)
                pady = max(minimum_pad * (max(ys) - min(ys)), .002)
                return [max(0, min(xs)-padx), max(0, min(ys)-pady),
                        min(1, max(xs)+padx), min(1, max(ys)+pady)]

            eyes = []
            nose = landmarks[1]
            eye_centers = [sum(landmarks[j].x for j in indices)/len(indices) for indices in (EYE_LEFT,EYE_RIGHT)]
            eye_gap = abs(eye_centers[0]-eye_centers[1])
            nose_position = (nose.x-min(eye_centers))/max(.001,eye_gap)
            profile = not .12 <= nose_position <= .88
            blink = {item.category_name: item.score for item in result.face_blendshapes[i]}
            for indices, key in ((EYE_LEFT, "eyeBlinkRight"), (EYE_RIGHT, "eyeBlinkLeft")):
                points = [landmarks[j] for j in indices]
                a,b,c,d,e,f = [(p.x*w, p.y*h) for p in points]
                aspect = (math.dist(b,f)+math.dist(c,e)) / max(1, 2*math.dist(a,d))
                box = bounds(points, .65)
                blink_score = float(blink[key]) if key in blink else None
                reported = [value for p in points for value in (p.visibility,p.presence) if value]
                reliable = bool(math.dist(a,d) >= (18 if profile else 12) and all(0 < value < 1 for value in box)
                                and blink_score is not None and all(value>=.5 for value in reported))
                closure = min(blink_score, max(0., min(1., (.30-aspect)/.15))) if reliable else None
                eyes.append(dict(box=box, blink=blink_score if reliable else None,
                                 closure=100*closure if closure is not None else None,
                                 openness=100*(1-closure) if closure is not None else None, closed=bool(aspect < .22 and blink.get(key, 0) > .6),
                                 reliable=reliable,
                                 aspect=aspect))
            box = bounds(landmarks, .06)
            # Pose geometry relative to the face box. No identity representation.
            sx, sy = max(.001, box[2]-box[0]), max(.001, box[3]-box[1])
            geometry = [[(landmarks[j].x-box[0])/sx, (landmarks[j].y-box[1])/sy, landmarks[j].z/sx]
                        for j in (33, 133, 263, 362, 1, 10, 152, 61, 291)]
            area = sx*sy
            confidence = min(.95, .58 + min(sx*w, sy*h)/400) * (.78 if profile else 1)
            center = math.dist(((box[0]+box[2])/2,(box[1]+box[3])/2),(.5,.5))
            smile = (blink["mouthSmileLeft"]+blink["mouthSmileRight"])*50*confidence if (
                min(sx*w,sy*h)>=36 and "mouthSmileLeft" in blink and "mouthSmileRight" in blink) else None
            detections.append(dict(box=box, eyes=eyes, landmarks=geometry, area=area, confidence=confidence,
                                   smile=smile, priority=area*(1-.6*center)))
        return sorted(detections, key=lambda item: item["priority"], reverse=True)
