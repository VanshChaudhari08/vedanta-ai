"""
Automated Batch Retraining Script for PyTorch YOLOv8 Models (100 Epochs)
Runs automated 100-epoch retraining on all crop datasets in models/
"""

import os
from pathlib import Path
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
OUTPUT_DIR = MODELS_DIR / "trained_100ep"

os.makedirs(OUTPUT_DIR, exist_ok=True)

# List of dataset configuration YAML files to train
DATASETS = [
    {
        "name": "my_dataset_100ep",
        "yaml": MODELS_DIR / "my_dataset" / "data.yaml",
        "output_name": "best_100ep.pt"
    },
    {
        "name": "plantdoc_multi_crop_100ep",
        "yaml": MODELS_DIR / "archive (1)" / "dataset.yaml",
        "output_name": "best_multi_crop_100ep.pt"
    }
]

def retrain_models():
    print("==========================================================")
    print("Starting Automated 100-Epoch Batch Training")
    print("==========================================================")
    
    for ds in DATASETS:
        yaml_path = ds["yaml"]
        if not yaml_path.exists():
            print(f"Skipping {ds['name']}: YAML file not found at {yaml_path}")
            continue

        print(f"\n---> Training Model: {ds['name']} for 100 Epochs...")
        model = YOLO("yolov8m.pt")  # Load base pretrained YOLOv8 medium model

        results = model.train(
            data=str(yaml_path),
            epochs=100,
            imgsz=640,
            batch=16,
            device=0 if os.system("nvidia-smi") == 0 else "cpu",
            cls=1.2,
            box=7.5,
            dfl=1.5,
            mosaic=1.0,
            mixup=0.15,
            project=str(OUTPUT_DIR),
            name=ds["name"]
        )

        best_weights = Path(results.save_dir) / "weights" / "best.pt"
        dest_weights = MODELS_DIR / ds["output_name"]

        if best_weights.exists():
            import shutil
            shutil.copy(best_weights, dest_weights)
            print(f"Successfully saved 100-epoch model weights to: {dest_weights}")

if __name__ == "__main__":
    retrain_models()
