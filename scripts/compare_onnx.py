"""Offline parity check on the bundled sample images; no network or scan writes."""
import json
from pathlib import Path
import sys

import cv2
import numpy as np
from ultralytics import YOLO

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from vedanta.onnx_detector import ONNXDetector

if __name__ == '__main__':
    original = YOLO(root / 'models/plant_disease_best.pt')
    exported = ONNXDetector(root / 'models/plant_disease_best.onnx')
    rows = []
    for path in sorted((root / 'static/home_page_img_examples').iterdir()):
        image = cv2.imread(str(path))
        if image is None:
            continue
        before = original.predict(image, conf=0.25, iou=0.4, verbose=False)[0]
        after = exported.predict(image, conf=0.25, iou=0.4)[0]
        expected = sorted([(int(b.cls[0]), float(b.conf[0]), b.xyxy[0].numpy()) for b in before.boxes], key=lambda b: (b[0], -b[1]))
        actual = sorted([(int(b.cls[0]), float(b.conf[0]), b.xyxy[0]) for b in after.boxes], key=lambda b: (b[0], -b[1]))
        assert len(expected) == len(actual), (path.name, len(expected), len(actual))
        max_conf, max_box = 0.0, 0.0
        for a, b in zip(expected, actual):
            assert a[0] == b[0], (path.name, a[0], b[0])
            max_conf = max(max_conf, abs(a[1] - b[1]))
            max_box = max(max_box, float(np.abs(a[2] - b[2]).max()))
        assert max_conf < 0.001 and max_box < 1.0, (path.name, max_conf, max_box)
        rows.append(dict(image=path.name, detections=len(actual), max_confidence_delta=max_conf, max_box_delta_px=max_box))
    print(json.dumps(rows, indent=2))
