"""Offline export only; requires local PyTorch/Ultralytics plus onnx."""
from pathlib import Path
import os

config_dir = Path(__file__).resolve().parents[1] / '.cache' / 'ultralytics'
config_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('YOLO_CONFIG_DIR', str(config_dir))
from ultralytics import YOLO

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    model = YOLO(root / 'models' / 'plant_disease_best.pt')
    model.export(format='onnx', imgsz=512, batch=1, dynamic=True,
                 simplify=False, opset=17, nms=False, device='cpu', half=False)
