"""YuNet face detection and EmotiEffLib pretrained expression estimates."""
from __future__ import annotations

import hashlib
import sys
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

BASE = Path(__file__).resolve().parent
MODEL_PATH = BASE / "models" / "face_detection_yunet_2023mar.onnx"
YUNET_URL = "https://huggingface.co/opencv/opencv_zoo/resolve/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
EMOTION_MODEL = "enet_b0_8_va_mtl"
MODEL_LABELS = ("anger", "contempt", "disgust", "fear", "happiness", "neutral", "sadness", "surprise")
DISPLAY_LABELS = ("happy", "sad", "angry", "neutral", "bored", "surprised", "fearful", "disgusted", "contempt")
MODEL_SCORE_KEYS = ("happy", "sad", "angry", "neutral", "surprised", "fearful", "disgusted", "contempt")


def _ensure_yunet() -> Path:
    if MODEL_PATH.is_file() and hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() == YUNET_SHA256:
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MODEL_PATH.with_suffix(".download")
    try:
        request = urllib.request.Request(YUNET_URL, headers={"User-Agent": "Yudhridh/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response, temporary.open("wb") as output:
            while block := response.read(1024 * 1024):
                output.write(block)
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        if digest != YUNET_SHA256:
            raise RuntimeError("YuNet download failed its SHA-256 integrity check.")
        temporary.replace(MODEL_PATH)
        return MODEL_PATH
    finally:
        temporary.unlink(missing_ok=True)


class EmotionDetector:
    """CPU inference with compact YuNet and EfficientNet-B0 ONNX emotion model."""

    LABELS = DISPLAY_LABELS

    def __init__(self):
        self._lock = threading.Lock()
        self._face_detector = None
        self._profile_cascade = None
        self._frontal_cascade = None
        self._recognizer = None
        self._model_error = None
        self.last_scores = {name: 0.0 for name in self.LABELS}
        self.last_label = "neutral"
        self.last_seen = 0.0
        self.last_box = None

    def _load_models(self, width: int, height: int):
        if self._model_error:
            raise RuntimeError(self._model_error)
        if self._face_detector is None:
            try:
                self._face_detector = cv2.FaceDetectorYN.create(
                    str(_ensure_yunet()), "", (width, height), 0.42, 0.3, 5000
                )
            except Exception as exc:
                self._model_error = f"Could not load YuNet face detector: {exc}"
                raise RuntimeError(self._model_error) from exc
        self._face_detector.setInputSize((width, height))
        if self._profile_cascade is None or self._frontal_cascade is None:
            cascade_dir = Path(getattr(getattr(cv2, "data", None), "haarcascades", ""))
            profile = cv2.CascadeClassifier(str(cascade_dir / "haarcascade_profileface.xml"))
            frontal = cv2.CascadeClassifier(str(cascade_dir / "haarcascade_frontalface_alt2.xml"))
            self._profile_cascade = None if profile.empty() else profile
            self._frontal_cascade = None if frontal.empty() else frontal
        if self._recognizer is None:
            try:
                from emotiefflib.facial_analysis import EmotiEffLibRecognizer
                self._recognizer = EmotiEffLibRecognizer(engine="onnx", model_name=EMOTION_MODEL)
            except Exception as exc:
                self._model_error = (
                    "Could not load EmotiEffLib ONNX model. Install requirements.txt and "
                    "allow the first-run model download. "
                    f"Python in use: {sys.executable}. Details: {exc}"
                )
                raise RuntimeError(self._model_error) from exc

    def _detect_faces(self, image):
        """Use lower-threshold YuNet, tilted-view retries, then profile/frontal cascades."""
        _, faces = self._face_detector.detect(image)
        if faces is not None and len(faces):
            return faces
        height, width = image.shape[:2]
        # YuNet is primarily trained on upright faces. Retry a few modest rotations
        # and map detections back to the original frame for a tilted head/camera.
        for angle in (-25, 25):
            matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
            rotated = cv2.warpAffine(image, matrix, (width, height),
                                     flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            _, tilted_faces = self._face_detector.detect(rotated)
            if tilted_faces is not None and len(tilted_faces):
                inverse = cv2.invertAffineTransform(matrix)
                mapped = []
                for row in tilted_faces:
                    x, y, w, h = [float(v) for v in row[:4]]
                    corners = np.array([[x, y, 1], [x + w, y, 1],
                                        [x + w, y + h, 1], [x, y + h, 1]], dtype=np.float32)
                    points = corners @ inverse.T
                    left, top = points.min(axis=0)
                    right, bottom = points.max(axis=0)
                    mapped.append([left, top, right - left, bottom - top, *row[4:].tolist()])
                return np.asarray(mapped, dtype=np.float32)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        scale = min(1.0, 480.0 / max(gray.shape))
        if scale < 1.0:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        detectors = [item for item in (self._profile_cascade, self._frontal_cascade) if item is not None]
        for detector in detectors:
            found = detector.detectMultiScale(gray, scaleFactor=1.08, minNeighbors=4,
                                              minSize=(36, 36), flags=cv2.CASCADE_SCALE_IMAGE)
            if len(found):
                return np.asarray([[x / scale, y / scale, w / scale, h / scale]
                                   for x, y, w, h in found], dtype=np.float32)
            if detector is self._profile_cascade:
                flipped = cv2.flip(gray, 1)
                found = detector.detectMultiScale(flipped, scaleFactor=1.08, minNeighbors=4,
                                                  minSize=(36, 36), flags=cv2.CASCADE_SCALE_IMAGE)
                if len(found):
                    return np.asarray([[(gray.shape[1] - x - w) / scale, y / scale,
                                        w / scale, h / scale] for x, y, w, h in found], dtype=np.float32)
        return []

    def process_jpeg(self, data: bytes):
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return {"detected": False, "emotion": self.last_label, "confidence": 0.0,
                    "scores": self.last_scores, "error": "Could not decode camera frame."}

        original_height, original_width = image.shape[:2]
        scale = min(1.0, 640.0 / max(original_width, original_height))
        if scale < 1:
            image = cv2.resize(image, (round(original_width * scale), round(original_height * scale)), interpolation=cv2.INTER_AREA)
        height, width = image.shape[:2]
        try:
            with self._lock:
                self._load_models(width, height)
                faces = self._detect_faces(image)
                if len(faces) == 0:
                    return {"detected": False, "emotion": self.last_label, "confidence": 0.0,
                            "scores": self.last_scores, "box": None,
                            "frame_size": [original_width, original_height], "source": "yunet+emotiefflib"}

                face = max(faces, key=lambda row: float(row[2] * row[3]))
                x, y, w, h = [int(round(value)) for value in face[:4]]
                pad_x, pad_y = int(w * 0.12), int(h * 0.12)
                left, top = max(0, x - pad_x), max(0, y - pad_y)
                right, bottom = min(width, x + w + pad_x), min(height, y + h + pad_y)
                crop = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2RGB)
                labels, predictions = self._recognizer.predict_emotions(crop, logits=False)
                values = np.asarray(predictions, dtype=np.float32).reshape(-1)
                class_values = values[:8]
                if class_values.size != 8 or not np.isfinite(class_values).all():
                    raise RuntimeError("The expression model returned an unexpected score vector.")

                by_model = {name: float(score) for name, score in zip(MODEL_LABELS, class_values)}
                valence = float(values[8]) if values.size > 8 else 0.0
                arousal = float(values[9]) if values.size > 9 else 0.0
                scores = {
                    "happy": by_model["happiness"], "sad": by_model["sadness"],
                    "angry": by_model["anger"], "neutral": by_model["neutral"],
                    "surprised": by_model["surprise"], "fearful": by_model["fear"],
                    "disgusted": by_model["disgust"], "contempt": by_model["contempt"],
                }
                now = time.monotonic()
                raw_box = [left / scale, top / scale, (right - left) / scale, (bottom - top) / scale]
                if self.last_box is not None and now - self.last_seen < 1.5:
                    box = [round(0.35 * new + 0.65 * old) for new, old in zip(raw_box, self.last_box)]
                else:
                    box = [round(value) for value in raw_box]
                if now - self.last_seen < 4.0:
                    scores = {name: round(0.35 * scores[name] + 0.65 * self.last_scores[name], 3)
                              for name in MODEL_SCORE_KEYS}
                    total = sum(scores.values()) or 1.0
                    scores = {name: round(value / total, 3) for name, value in scores.items()}
                # Low-energy neutral is a separate, weak boredom cue; it is not
                # one of the model's trained mutually exclusive categories.
                scores["bored"] = round(scores["neutral"] * max(0.0, min(1.0, (0.1 - arousal) / 0.8)), 3)
                scores = {name: scores[name] for name in self.LABELS}
                self.last_scores = scores
                self.last_seen = now
                self.last_box = box
                label = max(MODEL_SCORE_KEYS, key=scores.get)
                if label == "neutral" and arousal < -0.25 and scores["neutral"] >= 0.4:
                    label = "bored"
                self.last_label = label
                return {"detected": True, "emotion": label, "expression": labels[0].lower(),
                        "confidence": round(float(max(scores[name] for name in MODEL_SCORE_KEYS)), 3), "scores": scores,
                        "valence": round(valence, 3), "arousal": round(arousal, 3),
                        "box": box, "frame_size": [original_width, original_height],
                        "source": "yunet+emotiefflib-enet-b0"}
        except Exception as exc:
            return {"detected": False, "emotion": self.last_label, "confidence": 0.0,
                    "scores": self.last_scores, "error": str(exc), "source": "yunet+emotiefflib"}
