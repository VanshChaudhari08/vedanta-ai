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
    import numpy as np
    from vedanta.ai_engine import get_all_ai_models

    started = time.monotonic()
    models = get_all_ai_models()
    loaded_rss = process.memory_info().rss
    for model in models:
        model['model'].predict(np.zeros((640, 640, 3), dtype=np.uint8),
                               device='cpu', verbose=False)
    peak[0] = max(peak[0], process.memory_info().rss)
    print(json.dumps({
        'platform': sys.platform,
        'loaded_models': [model['name'] for model in models],
        'loaded_rss_mib': round(loaded_rss / 1024**2, 1),
        'peak_rss_mib': round(peak[0] / 1024**2, 1),
        'elapsed_seconds': round(time.monotonic() - started, 2),
        'note': 'Synthetic inference only; excludes full Django request overhead.',
    }, indent=2))
finally:
    stop.set()
    thread.join()
