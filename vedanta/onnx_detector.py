"""CPU YOLO detection adapter without importing PyTorch or Ultralytics.

Accepts the raw [1, 4 + classes, anchors] detection export only. Keeps the
existing pipeline's result interface, class-aware NMS, and exported letterboxing.
"""
import ast
import threading
from types import SimpleNamespace

import cv2
import numpy as np


def letterbox(image, size=512, stride=32):
    height, width = image.shape[:2]
    ratio = min(size / height, size / width)
    scaled = (round(width * ratio), round(height * ratio))
    dw, dh = (size - scaled[0]) % stride, (size - scaled[1]) % stride
    left, top = round(dw / 2 - 0.1), round(dh / 2 - 0.1)
    if (width, height) != scaled:
        image = cv2.resize(image, scaled, interpolation=cv2.INTER_LINEAR)
    image = cv2.copyMakeBorder(image, top, round(dh / 2 + 0.1),
        left, round(dw / 2 + 0.1), cv2.BORDER_CONSTANT, value=(114, 114, 114))
    tensor = np.ascontiguousarray(image[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)
    tensor /= 255.0
    return tensor, ratio, (left, top)


def decode(output, names, shape, ratio, padding, conf, iou):
    prediction = output[0].T
    if prediction.shape[1] != 4 + len(names):
        raise ValueError('Unsupported ONNX output layout; export raw detection output.')
    class_ids = prediction[:, 4:].argmax(axis=1)
    scores = prediction[np.arange(len(prediction)), class_ids + 4]
    selected = scores > conf
    centers, scores, class_ids = prediction[selected, :4], scores[selected], class_ids[selected]
    boxes = np.empty_like(centers)
    boxes[:, :2] = centers[:, :2] - centers[:, 2:] / 2
    boxes[:, 2:] = centers[:, :2] + centers[:, 2:] / 2
    order = scores.argsort()[::-1][:30000]
    area = np.maximum(boxes[:, 2:] - boxes[:, :2], 0).prod(axis=1)
    keep = []
    while len(order) and len(keep) < 300:
        current = order[0]
        keep.append(current)
        remaining = order[1:]
        lower = np.maximum(boxes[current, :2], boxes[remaining, :2])
        upper = np.minimum(boxes[current, 2:], boxes[remaining, 2:])
        intersection = np.maximum(upper - lower, 0).prod(axis=1)
        overlap = intersection / (area[current] + area[remaining] - intersection + 1e-7)
        order = remaining[(overlap <= iou) | (class_ids[remaining] != class_ids[current])]
    results = []
    for index in keep:
        box = boxes[index].copy()
        box[[0, 2]] = np.clip((box[[0, 2]] - padding[0]) / ratio, 0, shape[1])
        box[[1, 3]] = np.clip((box[[1, 3]] - padding[1]) / ratio, 0, shape[0])
        results.append(SimpleNamespace(xyxy=box[None], conf=np.array([scores[index]]),
                                       cls=np.array([class_ids[index]])))
    return results


class ONNXDetector:
    backend = 'onnx'

    def __init__(self, path):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        self.session = ort.InferenceSession(str(path), sess_options=options,
                                           providers=['CPUExecutionProvider'])
        self.input_name = self.session.get_inputs()[0].name
        metadata = self.session.get_modelmeta().custom_metadata_map
        self.names = {int(key): str(value) for key, value in ast.literal_eval(metadata['names']).items()}
        self.stride = int(metadata.get('stride', '32'))
        sizes = ast.literal_eval(metadata['imgsz'])
        if len(sizes) != 2 or sizes[0] != sizes[1]:
            raise ValueError('ONNX model must use a square reference image size.')
        self.image_size = int(sizes[0])
        self.lock = threading.Lock()

    def predict(self, source, conf=0.25, iou=0.4, verbose=False, **kwargs):
        with self.lock:
            tensor, ratio, padding = letterbox(source, size=self.image_size, stride=self.stride)
            output = self.session.run(None, {self.input_name: tensor})[0]
            boxes = decode(output, self.names, source.shape, ratio, padding, conf, iou)
            return [SimpleNamespace(boxes=boxes, names=self.names)]
