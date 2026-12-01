import os

import numpy as np
from PIL import Image


class NimaModel:
    def __init__(self, weights):
        os.environ["KERAS_BACKEND"] = "torch"
        import keras
        import torch
        torch.set_num_threads(max(1,min(4,torch.get_num_threads())))
        from keras.src.backend.torch.core import device_scope
        self.device_scope = device_scope
        with self.device_scope("cpu"):
            base = keras.applications.MobileNet(input_shape=(224, 224, 3), alpha=1.,
                                             include_top=False, weights=None, pooling="avg")
            self.model = keras.Model(base.input, keras.layers.Dense(10, activation="softmax")(base.output))
            self.model.load_weights(weights)

    def evaluate(self, image):
        import torch
        data = np.asarray(image.resize((224, 224), Image.Resampling.BILINEAR)).astype(np.float32)
        with self.device_scope("cpu"), torch.inference_mode():
            distribution = self.model(data[None] / 127.5 - 1., training=False).detach().cpu().numpy()[0]
        return float(distribution @ np.arange(1, 11))
