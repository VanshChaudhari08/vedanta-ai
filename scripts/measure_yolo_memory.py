"""Measure process RSS during model load and synthetic CPU inference.

Run: python scripts/measure_yolo_memory.py
This does not write scans or contact external AI services. Windows measurements
are advisory; repeat on Linux with the deployment dependencies for sizing.
"""
import json
from pathlib import Path
import sys
import threading
import time
import argparse
import tempfile

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
process = psutil.Process()
peak = [0]
stop = threading.Event()


def sample():
    while not stop.is_set():
        peak[0] = max(peak[0], process.memory_info().rss)
        stop.wait(0.01)


thread = threading.Thread(target=sample, daemon=True)
thread.start()
try:
    parser = argparse.ArgumentParser()
    parser.add_argument('--full', action='store_true', help='Include Django and full image annotation on bundled samples')
    parser.add_argument('--large', action='store_true', help='Also exercise a 16-million-pixel synthetic upload')
    args = parser.parse_args()
    import numpy as np
    from vedanta.ai_engine import get_all_ai_models

    started = time.monotonic()
    models = get_all_ai_models()
    loaded_rss = process.memory_info().rss
    for model in models:
        model['model'].predict(np.zeros((640, 640, 3), dtype=np.uint8),
                               device='cpu', verbose=False)
    if args.full:
        import os
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
        import django
        django.setup()
        from vedanta.ai_engine import analyze_plant_leaf_image
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            paths = list((root / 'static/home_page_img_examples').iterdir())
            if args.large:
                import cv2
                large_path = Path(folder) / 'large.jpg'
                cv2.imwrite(str(large_path), np.zeros((4000, 4000, 3), dtype=np.uint8))
                paths.append(large_path)
            for path in paths:
                analyze_plant_leaf_image(path, include_guidance=False, artifact_dir=folder)
    peak[0] = max(peak[0], process.memory_info().rss)
    print(json.dumps({
        'platform': sys.platform,
        'torch_imported': 'torch' in sys.modules,
        'full_pipeline': args.full,
        'large_image': args.large,
        'loaded_models': [model['name'] for model in models],
        'loaded_rss_mib': round(loaded_rss / 1024**2, 1),
        'peak_rss_mib': round(peak[0] / 1024**2, 1),
        'elapsed_seconds': round(time.monotonic() - started, 2),
        'note': 'Includes Django and annotation when --full is used; excludes HTTP/DB persistence and external guidance overhead. Windows RSS is advisory for Linux.',
    }, indent=2))
finally:
    stop.set()
    thread.join()
