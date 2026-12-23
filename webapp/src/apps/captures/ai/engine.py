"""The models at work, through onnxruntime on the CPU (a GPU when onnxruntime offers one): one model in memory at a time, loaded when
there is work and let go after IDLE seconds without any, with few threads so the server stays usable.

- `image_vector` and `text_vector`: SigLIP2's picture and sentence encoders; both give vectors of length 1 in one space, so the dot
  product of a sentence and a picture says how well the words describe it.
- `faces`: SCRFD finds faces and their five landmarks, each face is turned upright onto ArcFace's 112 px template and read as a
  512-number vector; two vectors of one person are close.

The image comes as a PIL picture already turned the right way (Captures' own smaller copies). Tests never load this module's
models: they give the worker an engine of their own (tests/captures_ai_helpers.py).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import ctypes
import gc
import json
import string
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from ....log import get_logger
from . import models

logger = get_logger(__name__)
IDLE = 120  # seconds without work before the model in memory is let go
THREADS = 2
FACE_SCORE = 0.7  # Immich's own minimum for a face
FACE_NMS = 0.4
FACE_SIZE = 640
ARCFACE = ((38.2946, 51.6963), (73.5318, 51.5014), (56.0252, 71.7366), (41.5493, 92.3655), (70.7299, 92.2041))  # where the eyes, nose and mouth sit in 112 px


class Engine:
    def __init__(self, data: Path, idle: float = IDLE, threads: int = THREADS):
        self.data, self.idle, self.threads = Path(data), idle, threads
        self._lock = threading.RLock()
        self._loaded: str = ""
        self._parts: dict[str, Any] = {}
        self._used = 0.0

    # ------------------------------------------------------------------ loading

    def _session(self, path: Path):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False  # memory goes back when the model is let go, not kept for the next run
        available = ort.get_available_providers()
        providers = [p for p in ("CUDAExecutionProvider", "ROCMExecutionProvider", "OpenVINOExecutionProvider") if p in available] + ["CPUExecutionProvider"]
        return ort.InferenceSession(str(path), sess_options=options, providers=providers)

    def _use(self, part: str) -> dict[str, Any]:
        """The parts of `part` (clip-visual, clip-textual or faces), loading them after letting go of whatever else is loaded."""
        with self._lock:
            self._used = time.monotonic()
            if self._loaded == part:
                return self._parts
            self.unload()
            started = time.monotonic()
            if part == "clip-visual":
                root = models.folder(self.data, "clip")
                cfg = json.loads((root / "visual" / "preprocess_cfg.json").read_text())
                self._parts = {"session": self._session(root / "visual" / "model.onnx"), "cfg": cfg}
            elif part == "clip-textual":
                from tokenizers import Tokenizer

                root = models.folder(self.data, "clip")
                config = json.loads((root / "config.json").read_text())
                length = int((config.get("text_cfg") or {}).get("context_length") or 64)
                tokenizer = Tokenizer.from_file(str(root / "textual" / "tokenizer.json"))
                pad = tokenizer.token_to_id("<pad>")
                tokenizer.enable_padding(length=length, pad_id=pad if pad is not None else 0)
                tokenizer.enable_truncation(max_length=length)
                self._parts = {"session": self._session(models.text_model(self.data)), "tokenizer": tokenizer}
            elif part == "faces":
                root = models.folder(self.data, "faces")
                self._parts = {"detect": self._session(root / "detection" / "model.onnx"), "read": self._session(root / "recognition" / "model.onnx")}
            else:
                raise ValueError(part)
            self._loaded = part
            logger.info("Loaded %s in %.1f s", part, time.monotonic() - started)
            return self._parts

    def unload(self) -> None:
        with self._lock:
            if self._loaded:
                logger.info("Let go of %s", self._loaded)
            self._loaded, self._parts = "", {}
            _give_back()

    def tidy(self) -> None:
        """Lets go of the model when it has not been used for IDLE seconds."""
        with self._lock:
            if self._loaded and time.monotonic() - self._used > self.idle:
                self.unload()

    @property
    def loaded(self) -> str:
        return self._loaded

    # ------------------------------------------------------------------ smart search

    def image_vector(self, image: Image.Image) -> list[float]:
        import numpy as np

        parts = self._use("clip-visual")
        cfg = parts["cfg"]
        size = cfg.get("size", 224)
        width, height = (size, size) if isinstance(size, int) else (int(size[0]), int(size[-1]))
        rgb = image.convert("RGB")
        if cfg.get("resize_mode", "squash") == "shortest":
            scale = max(width / rgb.width, height / rgb.height)
            rgb = rgb.resize((max(width, round(rgb.width * scale)), max(height, round(rgb.height * scale))), Image.Resampling.BICUBIC)
            left, top = (rgb.width - width) // 2, (rgb.height - height) // 2
            rgb = rgb.crop((left, top, left + width, top + height))
        else:
            rgb = rgb.resize((width, height), Image.Resampling.BICUBIC)
        pixels = np.asarray(rgb, dtype=np.float32) / 255.0
        pixels = (pixels - np.asarray(cfg.get("mean", (0.5, 0.5, 0.5)), dtype=np.float32)) / np.asarray(cfg.get("std", (0.5, 0.5, 0.5)), dtype=np.float32)
        session = parts["session"]
        out = session.run(None, {session.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]})[0][0]
        return (out / (np.linalg.norm(out) or 1.0)).astype(np.float32).tolist()

    def text_vector(self, text: str) -> list[float]:
        import numpy as np

        parts = self._use("clip-textual")
        session = parts["session"]
        given = session.get_inputs()[0]
        ids = parts["tokenizer"].encode(canonical(text)).ids
        kind = np.int32 if "int32" in given.type else np.int64
        out = session.run(None, {given.name: np.asarray([ids], dtype=kind)})[0][0]
        return (out / (np.linalg.norm(out) or 1.0)).astype(np.float32).tolist()

    # ------------------------------------------------------------------ faces

    def faces(self, image: Image.Image) -> list[dict[str, Any]]:
        """Every face: its box as parts of the picture's width and height, how sure the finder is, and its vector."""
        import numpy as np

        parts = self._use("faces")
        rgb = image.convert("RGB")
        scale = FACE_SIZE / max(rgb.width, rgb.height)
        small = rgb.resize((max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale))), Image.Resampling.BILINEAR)
        canvas = np.zeros((FACE_SIZE, FACE_SIZE, 3), dtype=np.float32)
        canvas[: small.height, : small.width] = np.asarray(small, dtype=np.float32)
        blob = ((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None]
        detect = parts["detect"]
        outputs = detect.run(None, {detect.get_inputs()[0].name: blob})
        boxes, scores, points = _decode(outputs)
        found = []
        for box, score, kps in zip(boxes, scores, points):
            box, kps = box / scale, kps / scale
            face = _upright(rgb, kps)
            pixels = ((np.asarray(face, dtype=np.float32) - 127.5) / 127.5).transpose(2, 0, 1)[None]
            read = parts["read"]
            vector = read.run(None, {read.get_inputs()[0].name: pixels})[0][0]
            vector = vector / (np.linalg.norm(vector) or 1.0)
            x1, y1, x2, y2 = (float(v) for v in box)
            found.append({"box": (max(0.0, x1 / rgb.width), max(0.0, y1 / rgb.height), min(1.0, x2 / rgb.width), min(1.0, y2 / rgb.height)),
                          "score": float(score), "vector": vector.astype(np.float32).tolist()})
        return found


def _give_back() -> None:
    """Hands freed memory back to the system (glibc keeps it otherwise), so a resting AI worker stays small."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def canonical(text: str) -> str:
    """The words as SigLIP2 was trained on them (open_clip's "canonicalize"): no punctuation, small letters, single spaces."""
    text = text.replace("_", " ").translate(str.maketrans("", "", string.punctuation)).lower()
    return " ".join(text.split())


def _decode(outputs: list[Any]):
    """SCRFD's nine outputs (scores, boxes and landmarks for strides 8, 16 and 32, two anchors per place) as boxes in 640 px."""
    import numpy as np

    boxes, scores, points = [], [], []
    for i, stride in enumerate((8, 16, 32)):
        score, delta, kps = outputs[i].reshape(-1), outputs[i + 3].reshape(-1, 4) * stride, outputs[i + 6].reshape(-1, 10) * stride
        cells = FACE_SIZE // stride
        ys, xs = np.mgrid[:cells, :cells]
        centres = np.repeat(np.stack([xs, ys], axis=-1).reshape(-1, 2) * stride, 2, axis=0).astype(np.float32)
        keep = score >= FACE_SCORE
        if not keep.any():
            continue
        c, d, k = centres[keep], delta[keep], kps[keep]
        boxes.append(np.concatenate([c - d[:, :2], c + d[:, 2:]], axis=1))
        points.append(np.stack([c[:, 0:1] + k[:, 0::2], c[:, 1:2] + k[:, 1::2]], axis=-1))
        scores.append(score[keep])
    if not boxes:
        return [], [], []
    boxes_all, scores_all, points_all = np.concatenate(boxes), np.concatenate(scores), np.concatenate(points)
    chosen = _nms(boxes_all, scores_all)
    return boxes_all[chosen], scores_all[chosen], points_all[chosen]


def _nms(boxes, scores) -> list[int]:
    import numpy as np

    order, keep = scores.argsort()[::-1], []
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    while order.size:
        i = int(order[0])
        keep.append(i)
        x1, y1 = np.maximum(boxes[i, 0], boxes[order[1:], 0]), np.maximum(boxes[i, 1], boxes[order[1:], 1])
        x2, y2 = np.minimum(boxes[i, 2], boxes[order[1:], 2]), np.minimum(boxes[i, 3], boxes[order[1:], 3])
        overlap = np.maximum(0, x2 - x1) * np.maximum(0, y2 - y1)
        order = order[1:][overlap / (areas[i] + areas[order[1:]] - overlap + 1e-9) <= FACE_NMS]
    return keep


def _upright(image: Image.Image, kps) -> Image.Image:
    """The face turned and scaled onto ArcFace's template (a similarity transform fitted to the five landmarks), 112 px."""
    import numpy as np

    src, dst = np.asarray(kps, dtype=np.float64), np.asarray(ARCFACE, dtype=np.float64)
    src_mean, dst_mean = src.mean(axis=0), dst.mean(axis=0)
    a, b = src - src_mean, dst - dst_mean
    u, s, vt = np.linalg.svd(b.T @ a / len(src))
    sign = np.diag([1.0, 1.0 if np.linalg.det(u) * np.linalg.det(vt) >= 0 else -1.0])
    rotation = u @ sign @ vt
    scale = np.trace(np.diag(s) @ sign) / a.var(axis=0).sum()
    forward = np.eye(3)
    forward[:2, :2] = scale * rotation
    forward[:2, 2] = dst_mean - scale * rotation @ src_mean
    back = np.linalg.inv(forward)  # PIL wants where each output pixel comes from
    return image.transform((112, 112), Image.Transform.AFFINE, tuple(back[:2].reshape(-1)), Image.Resampling.BILINEAR)
