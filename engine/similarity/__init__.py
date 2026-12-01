import cv2
import numpy as np
from PIL import ImageOps


class EmbeddingModel:
    def __init__(self, path):
        import torch
        from transformers import Dinov2Model
        self.torch = torch
        torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
        self.model = Dinov2Model.from_pretrained(str(path), local_files_only=True,
                                                  use_safetensors=True).eval()
        self.device = "cpu"
        if torch.backends.mps.is_available():
            try:
                self.model.to("mps")
                self.device = "mps"
            except RuntimeError:
                self.model.to("cpu")

    def encode(self, image):
        return self.encode_batch([image])[0]

    def encode_batch(self, images):
        torch = self.torch
        mean = np.asarray([.485, .456, .406], dtype=np.float32)
        deviation = np.asarray([.229, .224, .225], dtype=np.float32)
        pixels = np.stack([np.asarray(ImageOps.pad(img, (224, 224), color=(124,116,104))) for img in images]).astype(np.float32)
        batch = torch.from_numpy((pixels / 255 - mean) / deviation).permute(0, 3, 1, 2)
        with torch.inference_mode():
            try:
                vectors = self.model(pixel_values=batch.to(self.device)).last_hidden_state[:, 0].cpu()
            except (RuntimeError, NotImplementedError):
                if self.device == "cpu":
                    raise
                self.device = "cpu"
                self.model.to(self.device)
                vectors = self.model(pixel_values=batch).last_hidden_state[:, 0]
            vectors = torch.nn.functional.normalize(vectors, dim=1).numpy().astype("<f4")
        return [vector.tobytes() for vector in vectors]


def perceptual_hash(pixels):
    resized = cv2.resize(pixels, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    coeff = cv2.dct(resized)[:8, :8].flatten()
    flags = coeff > np.median(coeff[1:])
    return int.from_bytes(np.packbits(flags).tobytes(), "big").to_bytes(8, "big").hex()


def related(a, b):
    if not all((a.get("embedding"), b.get("embedding"), a.get("phash"), b.get("phash"))):
        return False
    sim = np.dot(np.frombuffer(a["embedding"], dtype="<f4"), np.frombuffer(b["embedding"], dtype="<f4"))
    distance = (int(a["phash"],16) ^ int(b["phash"],16)).bit_count()
    return distance <= 9 and sim >= .9
