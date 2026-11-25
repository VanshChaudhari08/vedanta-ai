import os
import uuid
import time
import json
import glob
import re
import base64
import logging
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote
import cv2
import numpy as np
from pathlib import Path

def YOLO(path):
    # Import PyTorch only when the legacy backend is actually selected.
    from ultralytics import YOLO as UltralyticsYOLO
    return UltralyticsYOLO(path)

# BASE PATHS
BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
STATIC_DIR = BASE_DIR / "static"
UPLOAD_ORIGINAL_DIR = BASE_DIR / ".private" / "uploads" / "original"
UPLOAD_ANNOTATED_DIR = BASE_DIR / ".private" / "uploads" / "annotated"

os.makedirs(UPLOAD_ORIGINAL_DIR, exist_ok=True)
os.makedirs(UPLOAD_ANNOTATED_DIR, exist_ok=True)

# INFERENCE & MULTI-MODEL SETTINGS (FOR 7-MODEL ENSEMBLE)
CONFIDENCE_THRESHOLD = 0.25
CONFIDENCE_THRESHOLD_DISEASE = 0.25
CONFIDENCE_THRESHOLD_HEALTHY = 0.45
IOU_THRESHOLD = 0.40
IOMIN_THRESHOLD = 0.55


# Professional color palette (BGR format for OpenCV)
COLOR_PALETTE = [
    (113, 204, 46),   # Green
    (185, 128, 41),   # Blue
    (60, 76, 231),    # Red
    (15, 196, 241),   # Yellow
    (182, 89, 155),   # Purple
    (156, 188, 26),   # Turquoise
    (34, 126, 230),   # Orange
    (168, 121, 253),  # Pink
    (201, 206, 0),    # Teal
    (254, 155, 162),  # Lavender
]


def get_color(index):
    return COLOR_PALETTE[index % len(COLOR_PALETTE)]


# CACHED MULTI-MODEL LOADER
_LOADED_MODELS_CACHE = None


def discover_model_files():
    """Discovers all .pt YOLO model files in models directory."""
    if not MODELS_DIR.exists():
        return []
    model_paths = glob.glob(os.path.join(str(MODELS_DIR), "*.pt"))
    model_paths += glob.glob(os.path.join(str(MODELS_DIR), "**", "*.pt"), recursive=True)
    model_paths = list(set(model_paths))

    def natural_key(path):
        filename = os.path.basename(path)
        return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', filename)]

    model_paths.sort(key=natural_key)
    return model_paths


def get_all_ai_models():
    """Cache the primary detector; load legacy models only if it is unavailable."""
    global _LOADED_MODELS_CACHE
    if _LOADED_MODELS_CACHE is not None and len(_LOADED_MODELS_CACHE) > 0:
        return _LOADED_MODELS_CACHE

    default_backend = 'onnx' if os.environ.get('RENDER_EXTERNAL_HOSTNAME') else 'pytorch'
    backend = os.environ.get('VEDANTA_INFERENCE_BACKEND', default_backend).lower()
    if backend == 'onnx':
        from .onnx_detector import ONNXDetector
        path = MODELS_DIR / 'plant_disease_best.onnx'
        detector = ONNXDetector(path)
        _LOADED_MODELS_CACHE = [{'name': 'plant_disease_best',
            'path': str(MODELS_DIR / 'plant_disease_best.pt'),
            'model': detector, 'color': get_color(0)}]
        return _LOADED_MODELS_CACHE
    if backend != 'pytorch':
        raise ValueError('VEDANTA_INFERENCE_BACKEND must be pytorch or onnx.')

    model_paths = discover_model_files()
    model_paths.sort(key=lambda path: Path(path).name != "plant_disease_best.pt")
    if not model_paths:
        raise FileNotFoundError("No PyTorch .pt model file found in models/ directory!")

    loaded_models = []
    print(f"--> [Vedanta AI Engine] Loading {len(model_paths)} multi-model weights from: {MODELS_DIR}")
    for idx, path in enumerate(model_paths):
        filename = os.path.basename(path)
        model_name = os.path.splitext(filename)[0]
        try:
            model = YOLO(path)
            color = get_color(idx)
            loaded_models.append({
                "name": model_name,
                "path": path,
                "model": model,
                "color": color
            })
            print(f"    [Loaded] {filename}")
            if model_name == "plant_disease_best":
                break
        except Exception as e:
            print(f"    [Error] Could not load {filename}: {e}")

    _LOADED_MODELS_CACHE = loaded_models
    return _LOADED_MODELS_CACHE


# OVERLAP & CROSS-MODEL NMS (test_plant_disease.py)
def calculate_overlap(box1, box2):
    x_left = max(box1["x1"], box2["x1"])
    y_top = max(box1["y1"], box2["y1"])
    x_right = min(box1["x2"], box2["x2"])
    y_bottom = min(box1["y2"], box2["y2"])

    if x_right <= x_left or y_bottom <= y_top:
        return 0.0, 0.0

    intersection = (x_right - x_left) * (y_bottom - y_top)
    area1 = (box1["x2"] - box1["x1"]) * (box1["y2"] - box1["y1"])
    area2 = (box2["x2"] - box2["x1"]) * (box2["y2"] - box2["y1"])
    union = area1 + area2 - intersection

    iou = intersection / union if union > 0 else 0.0
    min_area = min(area1, area2)
    iomin = intersection / min_area if min_area > 0 else 0.0

    return iou, iomin


def filter_duplicates(detections, iou_threshold=IOU_THRESHOLD, iomin_threshold=IOMIN_THRESHOLD):
    """Cross-Model Non-Maximum Suppression (NMS)."""
    sorted_dets = sorted(detections, key=lambda x: x["confidence"], reverse=True)
    final_dets = []

    for det in sorted_dets:
        keep = True
        for selected in final_dets:
            iou, iomin = calculate_overlap(det, selected)
            if iou > iou_threshold or iomin > iomin_threshold:
                keep = False
                break
        if keep:
            final_dets.append(det)

    return final_dets


def get_dynamic_scales(image_shape):
    """Computes thickness, font scale, and padding dynamically based on image dimensions."""
    h, w = image_shape[:2]
    ref_dim = min(h, w)
    scale_factor = max(0.4, min(ref_dim / 1000.0, 3.0))

    thickness = max(1, int(round(2.5 * scale_factor)))
    font_scale = max(0.35, 0.5 * scale_factor)
    padding = max(3, int(6 * scale_factor))

    return thickness, font_scale, padding


def draw_detections(image, detections, show_model_name=False):
    """Draws bounding boxes and label tags with anti-collision text placement."""
    annotated = image.copy()
    thickness, font_scale, padding = get_dynamic_scales(image.shape)
    font = cv2.FONT_HERSHEY_DUPLEX
    occupied_label_rects = []

    for det in detections:
        x1, y1, x2, y2 = det["x1"], det["y1"], det["x2"], det["y2"]
        disease = det["disease"]
        confidence = det["confidence"]
        color = det["color"]
        model_name = det["model_name"]

        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness)

        label = f"{model_name} | {disease} | {confidence * 100:.1f}%" if show_model_name else f"{disease} ({confidence * 100:.1f}%)"
        (tw, th), baseline = cv2.getTextSize(label, font, font_scale, max(1, thickness - 1))

        label_w = tw + padding * 2
        label_h = th + baseline + padding * 2

        label_x = x1
        label_y = y1 - 5

        if label_y - label_h < 0:
            if y2 + label_h < annotated.shape[0]:
                label_y = y2 + label_h + 5
            else:
                label_y = y1 + label_h + 5

        if label_x < 0:
            label_x = 0
        if label_x + label_w > annotated.shape[1]:
            label_x = max(0, annotated.shape[1] - label_w)

        box_rect = (label_x, label_y - label_h, label_w, label_h)
        attempts = 0
        while attempts < 10:
            collision = False
            for rx, ry, rw, rh in occupied_label_rects:
                if not (box_rect[0] + box_rect[2] <= rx or rx + rw <= box_rect[0] or
                        box_rect[1] + box_rect[3] <= ry or ry + rh <= box_rect[1]):
                    collision = True
                    break
            if collision:
                new_y = box_rect[1] + box_rect[3] + 4 + label_h
                if new_y <= annotated.shape[0]:
                    label_y = new_y
                    box_rect = (label_x, label_y - label_h, label_w, label_h)
                else:
                    break
                attempts += 1
            else:
                break

        occupied_label_rects.append(box_rect)

        cv2.rectangle(annotated, (label_x, label_y - label_h), (label_x + label_w, label_y), color, cv2.FILLED)
        cv2.putText(annotated, label, (label_x + padding, label_y - padding - baseline // 2), font, font_scale, (255, 255, 255), max(1, thickness - 1), cv2.LINE_AA)

    return annotated


def clean_label_name(raw_name, model_name=""):
    """
    Normalizes raw YOLO class names into clean readable disease names and species
    using model-specific context to prevent cross-crop label corruption.
    Returns: (cleaned_disease_name, species_name)
    """
    clean = str(raw_name).replace("_", " ").replace("-", " ").strip()
    clean = re.sub(r'\s+', ' ', clean)
    clean_lower = clean.lower()
    model_lower = str(model_name).lower()

    # Preserve the new multi-crop model's actual class instead of remapping it
    # through specialist assumptions (e.g. every tomato spot -> bacterial spot).
    if model_lower == "plant_disease_best":
        crops = ["bell pepper", "pepper bell", "apple", "banana", "blueberry",
                 "cauliflower", "cherry", "chilli", "corn", "grape", "groundnut",
                 "orange", "peach", "potato", "radish", "raspberry", "soyabean",
                 "soybean", "squash", "strawberry", "tomato"]
        species = next((c.title() for c in crops if clean_lower.startswith(c + " ")), "Crop")
        return clean.title(), species

    # 1. Multi-crop model: Corn_peach_strawberry_tomato.pt
    if "corn_peach_strawberry_tomato" in model_lower:
        if "peach" in clean_lower:
            return "Peach Bacterial Spot", "Peach"
        if "strawberry" in clean_lower:
            return "Strawberry Leaf Scorch", "Strawberry"
        if "tomato" in clean_lower:
            return "Tomato Late Blight", "Tomato"
        if "corn" in clean_lower or "rust" in clean_lower:
            return "Corn Common Rust", "Corn"

    # 2. Potato specialist: potato.pt
    if "potato" in model_lower:
        if "early" in clean_lower:
            return "Potato Early Blight", "Potato"
        if "late" in clean_lower:
            return "Potato Late Blight", "Potato"
        if "healthy" in clean_lower:
            return "Healthy Potato Leaf", "Potato"
        return clean.title(), "Potato"

    # 3. Tomato specialist: tomato_disease.pt
    if "tomato" in model_lower or "tomato" in clean_lower:
        if "bacterial" in clean_lower or "spot" in clean_lower:
            return "Tomato Bacterial Spot", "Tomato"
        if "early" in clean_lower and "blight" in clean_lower:
            return "Tomato Early Blight", "Tomato"
        if "late" in clean_lower and "blight" in clean_lower:
            return "Tomato Late Blight", "Tomato"
        if "mold" in clean_lower:
            return "Tomato Leaf Mold", "Tomato"
        if "septoria" in clean_lower:
            return "Tomato Septoria Leaf Spot", "Tomato"
        if "spider" in clean_lower or "mite" in clean_lower:
            return "Tomato Spider Mites", "Tomato"
        if "target" in clean_lower:
            return "Tomato Target Spot", "Tomato"
        if "curl" in clean_lower or "yellow" in clean_lower:
            return "Tomato Yellow Leaf Curl Virus", "Tomato"
        if "mosaic" in clean_lower:
            return "Tomato Mosaic Virus", "Tomato"
        if "healthy" in clean_lower:
            return "Healthy Tomato Leaf", "Tomato"
        return clean.title(), "Tomato"

    # 4. Corn specialist: corn_leaf_disease.pt
    if "corn" in model_lower or "corn" in clean_lower:
        if "common" in clean_lower or "rust" in clean_lower:
            return "Corn Common Rust", "Corn"
        if "gray" in clean_lower or "grey" in clean_lower:
            return "Corn Gray Leaf Spot", "Corn"
        if "northern" in clean_lower or "blight" in clean_lower:
            return "Corn Northern Leaf Blight", "Corn"
        if "healthy" in clean_lower:
            return "Healthy Corn Foliage", "Corn"
        return clean.title(), "Corn"

    # 5. Cotton specialist: Cotton.pt
    if "cotton" in model_lower or "cotton" in clean_lower:
        if "fresh" in clean_lower or "healthy" in clean_lower:
            if "plant" in clean_lower:
                return "Healthy Cotton Plant", "Cotton"
            return "Healthy Cotton Leaf", "Cotton"
        if "plant" in clean_lower:
            return "Cotton Plant Disease", "Cotton"
        return "Cotton Leaf Blight", "Cotton"

    # 6. Tea specialist: tea_leaf.pt
    if "tea" in model_lower or any(k in clean_lower for k in ["algal leaf spot", "brown blight", "grey blight", "grey-blight"]):
        if "algal" in clean_lower:
            return "Tea Algal Leaf Spot", "Tea"
        if "brown" in clean_lower:
            return "Tea Brown Blight", "Tea"
        if "grey" in clean_lower or "gray" in clean_lower:
            return "Tea Grey Blight", "Tea"
        return clean.title(), "Tea"

    # 7. Wheat specialist: wheat_disease_combined_better.pt
    if "wheat" in model_lower or any(k in clean_lower for k in ["leaf rust", "yellow rust", "stem rust", "powdery mildew", "smut", "barley yellow dwarf", "crownandrootrot"]):
        if "leaf rust" in clean_lower or "leaf_rust" in clean_lower:
            return "Wheat Leaf Rust", "Wheat"
        if "yellow rust" in clean_lower or "stripe" in clean_lower or "yellow_rust" in clean_lower:
            return "Wheat Yellow Rust", "Wheat"
        if "stem rust" in clean_lower or "stem_rust" in clean_lower:
            return "Wheat Stem Rust", "Wheat"
        if "powdery" in clean_lower or "mildew" in clean_lower:
            return "Wheat Powdery Mildew", "Wheat"
        if "smut" in clean_lower:
            return "Wheat Loose Smut", "Wheat"
        if "barley" in clean_lower or "dwarf" in clean_lower:
            return "Barley Yellow Dwarf", "Barley / Wheat"
        if "septoria" in clean_lower:
            return "Wheat Septoria", "Wheat"
        if "crown" in clean_lower or "root" in clean_lower:
            return "Wheat Crown and Root Rot", "Wheat"
        if "healthy" in clean_lower:
            return "Healthy Wheat Foliage", "Wheat"
        return clean.title(), "Wheat"

    # General Fallbacks
    if "healthy" in clean_lower:
        return "Healthy Plant Leaf", "General Crop"
    return clean.title(), "Crop"


def is_crop_marker_label(raw_name, model_name, species):
    """Recognize crop-only leaf classes from the multi-crop model."""
    if str(model_name).lower() != "plant_disease_best" or not species:
        return False
    label = re.sub(r'[_-]+', ' ', str(raw_name)).strip().lower()
    prefix = re.sub(r'[_-]+', ' ', str(species)).strip().lower()
    if prefix in {"crop", "general crop", "unknown", "unknown crop"}:
        return False
    if not label.startswith(prefix + " "):
        return False
    return label[len(prefix):].strip() in {"leaf", "leaves"}


def crop_from_overlapping_marker(detection, crop_markers, minimum_overlap=0.25):
    """Return a crop only when one crop marker overlaps this generic detection."""
    crops = set()
    for marker in crop_markers:
        if marker.get("model_name") != detection.get("model_name"):
            continue
        _, overlap = calculate_overlap(detection, marker)
        if overlap >= minimum_overlap:
            crops.add((marker.get("species"), marker.get("crop_family")))
    if len(crops) != 1:
        return None
    species, crop_family = next(iter(crops))
    return (species, crop_family) if species and crop_family else None


def unavailable_guidance(disease_name, species=None):
    """Represent missing guidance without inventing clinical observations."""
    message = "Guidance unavailable. Please retry image analysis."
    return {
        "disease_name": disease_name, "species": species or "Crop",
        "scientific_name": "Unconfirmed", "severity": "Unknown",
        "category": "Guidance unavailable", "symptoms": [], "causes": [],
        "organic_treatment": message, "chemical_treatment": message,
        "fertilizer": message, "prevention": []
    }


def get_registered_models_metadata():
    """Inventory real weight files and metadata already inspected by the loader.

    Presence is not proof of successful loading, and saved confidence is not
    validation accuracy. No inference or checkpoint loading occurs here.
    """
    root=MODELS_DIR.resolve()
    from .model_inspection import read_manifest,matching_inspection
    manifest=read_manifest()
    loaded={}
    for item in _LOADED_MODELS_CACHE or []:
        if item.get('path'):
            loaded[str(Path(item['path']).resolve())]=item
    inventory=[]
    for filename in discover_model_files():
        path=Path(filename)
        if not path.resolve().is_relative_to(root) or not path.is_file():continue
        try:size=path.stat().st_size
        except OSError:continue
        runtime=loaded.get(str(path.resolve()))
        inspection=matching_inspection(path.resolve(),root,manifest)
        labels=[];inspected=False
        if runtime:
            try:
                names=runtime['model'].names
                if isinstance(names,dict):labels=list(names.values());inspected=True
                elif isinstance(names,(list,tuple)):labels=list(names);inspected=True
                labels=[str(label) for label in labels]
            except (AttributeError,KeyError,TypeError):pass
        if not inspected and inspection:
            labels=inspection['classes'];inspected=True
        crops=sorted({clean_label_name(label,path.stem)[1] for label in labels})
        crops=[crop for crop in crops if crop and crop.lower() not in ('crop','general crop','unknown','unknown crop')]
        inventory.append({
            'filename':path.relative_to(MODELS_DIR).as_posix(),'model_name':path.stem,
            'display_name':path.stem.replace('_',' '),'file_size_bytes':size,
            'file_size_mb':size/(1024*1024),'is_loaded':bool(runtime),
            'status':'Loaded in this worker' if runtime else 'Available on disk',
            'architecture':inspection.get('architecture','YOLO (PyTorch)') if inspection else ('YOLO (PyTorch)' if runtime else 'Not inspected'),
            'classes':labels,'classes_count':len(labels) if inspected else None,
            'metadata_inspected':inspected,'crops':crops,
            'accuracy_score':None,'inference_latency_ms':None,
            'cpu_benchmark':inspection.get('benchmark') if inspection else None,
            'metadata_inspected_at':inspection.get('inspected_at') if inspection else None,
        })
    return inventory


def get_models_for_crop(loaded_models, target_crop):
    """Filters active models matching the specified target crop."""
    primary = [item for item in loaded_models if item["name"] == "plant_disease_best"]
    if primary:
        return primary
    if not target_crop or target_crop.lower() in ["auto", "all", "", "none"]:
        return loaded_models

    crop = target_crop.lower().strip()
    filtered = []
    for item in loaded_models:
        m_name = item["name"].lower()
        if crop in ["tomato", "tamatar"] and ("tomato" in m_name):
            filtered.append(item)
        elif crop in ["potato", "aloo"] and ("potato" in m_name):
            filtered.append(item)
        elif crop in ["corn", "maize", "makka"] and ("corn" in m_name):
            filtered.append(item)
        elif crop in ["cotton", "kapas"] and ("cotton" in m_name):
            filtered.append(item)
        elif crop in ["tea", "chai"] and ("tea" in m_name):
            filtered.append(item)
        elif crop in ["wheat", "gehu", "barley"] and ("wheat" in m_name):
            filtered.append(item)
        elif crop in ["peach", "strawberry"] and ("peach" in m_name or "strawberry" in m_name):
            filtered.append(item)
    return filtered if filtered else loaded_models


def get_image_guidance(image, detections, disease_name, species):
    """Generate per-upload observations; keep model labels and boxes authoritative."""
    fallback = unavailable_guidance(disease_name, species)
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return fallback, "unavailable", "missing_api_key"
    try:
        preview = image.copy()
        if max(preview.shape[:2]) > 1024:
            preview = cv2.resize(preview, None, fx=1024 / max(preview.shape[:2]),
                                 fy=1024 / max(preview.shape[:2]))
        ok, encoded = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise ValueError("Image encoding failed")
        evidence = [{k: d[k] for k in ("disease", "species", "confidence", "bbox")}
                    for d in detections]
        prompt = (
            "Inspect this uploaded plant image and the YOLO detections below. "
            "Return a JSON object with scientific_name, severity, category, symptoms "
            "(array of visible observations), causes (array of possible causes), "
            "organic_treatment, chemical_treatment, fertilizer, prevention (array). "
            "Use exactly these field names. Text fields must be plain strings; "
            "symptoms, causes and prevention must be arrays of plain strings. "
            "scientific_name means the likely causal organism associated with the PRIMARY "
            "MODEL CONDITION, not an organism visually confirmed in the photograph. "
            "For a named disease, use your plant pathology knowledge to provide its "
            "associated pathogen or pest's scientific name. When several species cause "
            "the condition, give the known genus or species group instead of guessing "
            "an exact species. Lack of microscopic evidence alone is not a reason to "
            "omit a known disease association. Do not claim the image confirms it. "
            "For a healthy or inconclusive model result, state 'Not applicable' or "
            "'Unknown condition' as appropriate, without asserting no pathogen is present. "
            "If the named disease association itself is unknown to you, explain that "
            "briefly; never invent a name or return null. "
            "An empty causes array is allowed when causes cannot be established. "
            "organic_treatment must describe suitable biological or cultural management; "
            "chemical_treatment must explain whether chemicals are appropriate for this "
            "condition, without recommending fungicides for viral or insect conditions. "
            "fertilizer must address nutrition without claiming fertilizer cures infection. "
            "prevention must be specific to the detected crop and condition. "
            "Use image-specific evidence. Do not claim a confirmed pathogen from a photo, "
            "invent unseen symptoms, or prescribe pesticide doses. Mention uncertainty. "
            "A class ending in leaf alone does not establish health or disease. "
            "If no detections exist, say diagnosis is inconclusive. "
            "Do not change the model diagnosis or invent bounding boxes. "
            f"Image dimensions: {image.shape[1]}x{image.shape[0]}. "
            f"Primary model condition: {disease_name}; crop: {species}. "
            f"Model evidence: {json.dumps(evidence)}"
        )
        text_fields = ("scientific_name", "severity", "category", "organic_treatment",
                       "chemical_treatment", "fertilizer")
        properties = {field: {"type": "STRING"} for field in text_fields}
        properties.update({field: {"type": "ARRAY", "items": {"type": "STRING"}}
                           for field in ("symptoms", "causes", "prevention")})
        payload = {
            "contents": [{"role": "user", "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg",
                                 "data": base64.b64encode(encoded).decode("ascii")}}
            ]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": {"type": "OBJECT", "properties": properties,
                                   "required": list(properties)},
                "maxOutputTokens": 4096,
            },
        }
        model_name = quote(os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"), safe="")
        request = Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                          data=json.dumps(payload).encode("utf-8"),
                          headers={"X-goog-api-key": key, "Content-Type": "application/json",
                                   "User-Agent": "Vedanta/1.0", "Accept": "application/json"})
        for attempt in range(2):
            try:
                with urlopen(request, timeout=20) as response:
                    result = json.load(response)
                break
            except HTTPError as exc:
                if attempt == 0 and exc.code in (502, 503, 504):
                    exc.close()
                    time.sleep(1)
                    continue
                raise
        candidate = result["candidates"][0]
        if candidate.get("finishReason", "STOP") != "STOP":
            raise ValueError("Incomplete or blocked Gemini response")
        generated = json.loads("".join(part.get("text", "")
                                      for part in candidate["content"]["parts"]
                                      if not part.get("thought")))
        if not isinstance(generated, dict):
            raise ValueError("Expected guidance object")
        # An unknown pathogen name must not discard otherwise usable guidance.
        if generated.get("scientific_name") is None:
            generated["scientific_name"] = "Not identified from this image"
        for field in ("scientific_name", "severity", "category", "organic_treatment",
                      "chemical_treatment", "fertilizer"):
            if not isinstance(generated.get(field), str) or not generated[field].strip():
                raise ValueError("Invalid guidance text")
        for field in ("symptoms", "causes", "prevention"):
            if not isinstance(generated.get(field), list) or not all(
                    isinstance(v, str) and v.strip() for v in generated[field]):
                raise ValueError("Invalid guidance list")
        return {**fallback, **{k: generated[k] for k in fallback
                              if k not in ("disease_name", "species")}}, "gemini_vision", None
    except HTTPError as exc:
        error = {401: "invalid_api_key", 403: "access_denied", 404: "model_unavailable",
                 429: "rate_limited"}.get(exc.code, f"gemini_http_{exc.code}")
        # Log status only: never log credentials, uploaded image data, or raw responses.
        logging.getLogger(__name__).warning("Gemini guidance failed: %s", error)
        return fallback, "unavailable", error
    except (URLError, TimeoutError, OSError):
        logging.getLogger(__name__).warning("Gemini guidance failed: connection_or_timeout")
        return fallback, "unavailable", "connection_or_timeout"
    except (ValueError, KeyError, IndexError, TypeError):
        logging.getLogger(__name__).warning("Gemini guidance failed: invalid_response")
        return fallback, "unavailable", "invalid_response"


def analyze_plant_leaf_image(image_input_path, target_crop=None, include_guidance=True, artifact_dir=None):
    """
    Precision Multi-Model AI Inference Pipeline with Crop Isolation:
    1. Loads YOLO models (filters by target_crop if explicitly specified, or runs active models).
    2. Runs inference with calibrated thresholds:
       - CONFIDENCE_THRESHOLD_DISEASE (0.25): preserves early-stage and subtle pathogen lesions.
       - CONFIDENCE_THRESHOLD_HEALTHY (0.45): eliminates low-confidence foliage background noise.
    3. Resolves cross-model conflicting predictions & Solanaceae cross-crop overlap:
       - When a Potato leaf image is uploaded, prevents Tomato models (or Cotton/Corn/Tea)
         from hijacking the diagnosis or drawing overlapping bounding boxes.
       - Disambiguates Potato Blight vs. Tomato Blight: prioritizes dedicated potato specialist
         when potato blights are detected and exclusive tomato diseases are absent.
       - Disqualifies generic models (Cotton, generic foliage) in favor of specific foliar pathology.
    4. Strict Single-Model Bounding Box Isolation:
       - Purges 100% of foreign crop bounding boxes. Only detections from the winning model
         are retained and drawn, completely eliminating overlapping boxes from different models.
    5. Pathology Trumps Healthy:
       - If verified disease lesions are detected, 'Healthy' boxes are discarded.
       - Resolves false 'Healthy' predictions by capturing genuine disease lesions >= 0.25.
    6. Applies Intra-Model NMS to eliminate duplicate or nested bounding boxes.
    7. Dynamically renders bounding boxes and badges with OpenCV anti-collision label placement.
    8. Returns comprehensive agricultural guidance and diagnostic payload.
    """
    started = time.perf_counter()
    all_models = get_all_ai_models()
    models_loaded = time.perf_counter()
    models_to_run = get_models_for_crop(all_models, target_crop)

    image_path = str(image_input_path)
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Input image not found: {image_path}")

    image = cv2.imread(image_path)
    if image is None:
        raise ValueError(f"OpenCV could not read image at {image_path}")

    h, w = image.shape[:2]
    raw_detections = []

    # 1. Execute inference across candidate models
    for item in models_to_run:
        model_name = item["name"]
        model = item["model"]
        color = item["color"]

        try:
            results = model.predict(source=image, conf=CONFIDENCE_THRESHOLD_DISEASE, iou=IOU_THRESHOLD, verbose=False)
            result = results[0]
            if len(result.boxes) > 0:
                for box in result.boxes:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    raw_conf = float(box.conf[0])
                    class_id = int(box.cls[0])
                    raw_disease = result.names[class_id]
                    clean_name, species_hint = clean_label_name(raw_disease, model_name=model_name)

                    is_healthy = any(w in clean_name.lower() for w in ["healthy", "fresh"])
                    is_crop_marker = is_crop_marker_label(raw_disease, model_name, species_hint)

                    # Discard weak foliage background detections
                    if is_healthy and raw_conf < CONFIDENCE_THRESHOLD_HEALTHY:
                        continue

                    # Group into canonical crop families
                    sp_lower = species_hint.lower()
                    if "potato" in sp_lower:
                        crop_family = "Potato"
                    elif "tomato" in sp_lower:
                        crop_family = "Tomato"
                    elif "corn" in sp_lower:
                        crop_family = "Corn"
                    elif "cotton" in sp_lower:
                        crop_family = "Cotton"
                    elif "tea" in sp_lower:
                        crop_family = "Tea"
                    elif "wheat" in sp_lower or "barley" in sp_lower:
                        crop_family = "Wheat"
                    elif "peach" in sp_lower:
                        crop_family = "Peach"
                    elif "strawberry" in sp_lower:
                        crop_family = "Strawberry"
                    else:
                        crop_family = species_hint

                    raw_detections.append({
                        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                        "confidence": raw_conf,
                        "raw_confidence": raw_conf,
                        "class_id": class_id,
                        "disease": clean_name,
                        "species": species_hint,
                        "crop_family": crop_family,
                        "model_name": model_name,
                        "is_healthy": is_healthy,
                        "is_crop_marker": is_crop_marker,
                        "color": color,
                        "bbox": [x1, y1, x2, y2]
                    })
        except Exception as e:
            if getattr(model, 'backend', None) == 'onnx':
                # A runtime failure must not be presented as an inconclusive scan.
                raise
            print(f"--> [Inference Error] Model '{model_name}' failed: {e}")

    # Generic disease labels such as "Bacterial Spot" do not identify a crop.
    # If this same multi-crop model also detects a crop-only leaf box overlapping
    # the disease box, use that visual evidence to attach the crop dynamically.
    crop_markers = [d for d in raw_detections if d.get("is_crop_marker")]
    for detection in raw_detections:
        if detection.get("species", "").casefold() not in {"crop", "general crop", "unknown", "unknown crop"}:
            continue
        inferred = crop_from_overlapping_marker(detection, crop_markers)
        if inferred:
            detection["species"], detection["crop_family"] = inferred
            logging.getLogger(__name__).info(
                "Crop resolved from overlapping model evidence crop=%s disease=%s model=%s",
                detection["species"], detection["disease"], detection["model_name"])

    # 2. Automated Crop Family Isolation & Solanaceae Disambiguation
    if raw_detections:
        crop_groups = {}
        for d in raw_detections:
            cf = d["crop_family"]
            if cf not in crop_groups:
                crop_groups[cf] = {
                    "detections": [],
                    "disease_dets": [],
                    "healthy_dets": [],
                    "crop_markers": [],
                    "max_disease_conf": 0.0,
                    "max_healthy_conf": 0.0,
                    "score": 0.0,
                    "models": set()
                }
            crop_groups[cf]["detections"].append(d)
            crop_groups[cf]["models"].add(d["model_name"])
            if d["is_crop_marker"]:
                crop_groups[cf]["crop_markers"].append(d)
            elif d["is_healthy"]:
                crop_groups[cf]["healthy_dets"].append(d)
                crop_groups[cf]["max_healthy_conf"] = max(crop_groups[cf]["max_healthy_conf"], d["confidence"])
            else:
                crop_groups[cf]["disease_dets"].append(d)
                crop_groups[cf]["max_disease_conf"] = max(crop_groups[cf]["max_disease_conf"], d["confidence"])

        # Calculate pathology-weighted diagnostic evidence for each crop
        for cf, data in crop_groups.items():
            is_generic = (cf == "Cotton")
            has_dis = len(data["disease_dets"]) > 0
            if has_dis:
                # Primary component is the peak disease confidence; bounded bonus for multi-lesion evidence
                base = data["max_disease_conf"] * 2.0 + min(len(data["disease_dets"]), 3) * 0.1
                data["score"] = base * (0.65 if is_generic else 1.0)
            else:
                data["score"] = data["max_healthy_conf"] * 0.8 * (0.60 if is_generic else 1.0)

        # SOLANACEAE DISAMBIGUATION: Potato vs. Tomato
        if "Potato" in crop_groups and "Tomato" in crop_groups:
            p_data = crop_groups["Potato"]
            t_data = crop_groups["Tomato"]

            # Tomato-exclusive non-blight pathogens
            TOMATO_EXCLUSIVE_KEYWORDS = [
                "bacterial spot", "leaf mold", "septoria", "spider", "mite",
                "target spot", "yellow leaf curl", "mosaic"
            ]
            has_tomato_exclusive = any(
                any(k in d["disease"].lower() for k in TOMATO_EXCLUSIVE_KEYWORDS)
                for d in t_data["disease_dets"]
                if d["confidence"] >= 0.40
            )

            has_potato_blight = any(
                any(k in d["disease"].lower() for k in ["early blight", "late blight"])
                for d in p_data["disease_dets"]
            )

            if not has_tomato_exclusive:
                # When tomato only detects blights, and potato detects blight:
                if has_potato_blight:
                    # Give decisive preference to the dedicated potato specialist
                    if p_data["max_disease_conf"] >= (t_data["max_disease_conf"] - 0.15):
                        p_data["score"] += 3.0
                    elif p_data["max_disease_conf"] >= 0.80:
                        p_data["score"] += 3.0
                elif p_data["max_healthy_conf"] >= 0.55 and t_data["max_disease_conf"] < 0.65:
                    # Healthy potato foliage: suppress weak tomato cross-crop false-positives
                    p_data["score"] += 2.0
            else:
                # Tomato model detected a confirmed tomato-exclusive disease
                if t_data["max_disease_conf"] >= 0.45:
                    t_data["score"] += 2.0

        # Choose the winning authoritative crop family
        winning_crop = max(crop_groups.keys(), key=lambda c: crop_groups[c]["score"])
        winning_crop_data = crop_groups[winning_crop]

        # Identify primary detecting model for the winning crop
        best_model_name = None
        best_model_conf = -1.0
        for m_name in winning_crop_data["models"]:
            m_dets = [d for d in winning_crop_data["detections"] if d["model_name"] == m_name]
            m_dis = [d for d in m_dets if not d["is_healthy"] and not d["is_crop_marker"]]
            top_c = max([d["confidence"] for d in m_dis], default=0.0) if m_dis else max([d["confidence"] for d in m_dets], default=0.0)
            if top_c > best_model_conf:
                best_model_conf = top_c
                best_model_name = m_name

        # CROP & MODEL ISOLATION: Purge ALL detections from other crops and other models
        # Eliminates 100% of conflicting predictions and overlapping boxes from competing models
        isolated_dets = [
            d for d in winning_crop_data["detections"]
            if d["model_name"] == best_model_name
        ]

        # PATHOLOGY TRUMPS HEALTHY WITHIN THE WINNING MODEL
        disease_dets = [d for d in isolated_dets if not d["is_healthy"] and not d["is_crop_marker"]]
        has_confirmed_disease = bool(disease_dets)
        if has_confirmed_disease:
            # Plant is diseased: strip any background 'Healthy' boxes
            final_candidates = disease_dets
        else:
            final_candidates = [d for d in isolated_dets if d["is_healthy"]]

        # Intra-Model Non-Maximum Suppression (NMS) to eliminate duplicate/nested boxes
        final_detections = filter_duplicates(final_candidates, IOU_THRESHOLD, IOMIN_THRESHOLD)

    else:
        winning_crop = "General Crop"
        best_model_name = "Vedanta AI Vision Ensemble"
        final_detections = []

    # 3. Dynamic OpenCV Annotation
    annotated = draw_detections(image, final_detections, show_model_name=False)

    if len(final_detections) > 0:
        top_det = final_detections[0]
        top_disease_name = top_det["disease"]
        top_species = top_det.get("species", winning_crop)
        top_model_name = top_det["model_name"]
        top_confidence = top_det["confidence"] * 100.0
    else:
        # Check if any model detected clean healthy foliage
        healthy_candidates = [d for d in raw_detections if d["is_healthy"]]
        if healthy_candidates:
            top_h = max(healthy_candidates, key=lambda d: d["confidence"])
            top_disease_name = top_h["disease"]
            top_species = top_h["species"]
            top_model_name = top_h["model_name"]
            top_confidence = top_h["confidence"] * 100.0
        else:
            top_disease_name = "Inconclusive - No Leaf Condition Detected"
            top_species = "General Crop"
            top_model_name = "Vedanta AI Vision Ensemble"
            top_confidence = 0.0

        badge_text = "Inconclusive - upload a clear leaf photo"
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(annotated, badge_text, (20, 40), font, 0.7, (34, 139, 34), 2, cv2.LINE_AA)

    # 4. Save Processed Artifacts
    file_uuid = uuid.uuid4().hex
    filename_orig = f"leaf_orig_{file_uuid}.jpg"
    filename_annot = f"leaf_annotated_{file_uuid}.jpg"

    orig_dest = (Path(artifact_dir) / 'original' if artifact_dir else UPLOAD_ORIGINAL_DIR) / filename_orig
    annot_dest = (Path(artifact_dir) / 'annotated' if artifact_dir else UPLOAD_ANNOTATED_DIR) / filename_annot
    orig_dest.parent.mkdir(parents=True, exist_ok=True)
    annot_dest.parent.mkdir(parents=True, exist_ok=True)

    if not cv2.imwrite(str(orig_dest), image) or not cv2.imwrite(str(annot_dest), annotated):
        raise OSError('Unable to save scan artifacts')

    # Calculate affected area percentage estimate
    total_area = h * w
    bbox_area = sum((d["x2"] - d["x1"]) * (d["y2"] - d["y1"]) for d in final_detections if not d["is_healthy"] and not d["disease"].lower().endswith(" leaf"))
    affected_pct = min(100.0, round((bbox_area / total_area) * 100.0, 1)) if final_detections else 0.0

    # Fetch agricultural guidance
    guidance_started = time.perf_counter()
    if include_guidance:
        guidance, guidance_source, guidance_error = get_image_guidance(
            image, final_detections, top_disease_name, top_species)
    else:
        guidance = unavailable_guidance(top_disease_name, top_species)
        guidance.update(scientific_name="Loading guidance…", category="Guidance loading",
                        organic_treatment="Loading guidance…", chemical_treatment="Loading guidance…",
                        fertilizer="Loading guidance…")
        guidance_source, guidance_error = "pending", None
    finished = time.perf_counter()
    timings = {
        "model_loading": round(models_loaded - started, 3),
        "detection_and_annotation": round(guidance_started - models_loaded, 3),
        "gemini_guidance": round(finished - guidance_started, 3),
        "total": round(finished - started, 3),
    }
    logging.getLogger(__name__).info("Image analysis seconds: %s", timings)

    return {
        "success": True,
        "timings_seconds": timings,
        "guidance_source": guidance_source,
        "guidance_error": guidance_error,
        "diagnosis_status": "detected" if final_detections else "inconclusive",
        "disease_name": guidance["disease_name"],
        "scientific_name": guidance["scientific_name"],
        "species": guidance["species"],
        "severity": guidance["severity"],
        "category": guidance["category"],
        "confidence_score": round(top_confidence, 1),
        "affected_percentage": affected_pct,
        "original_image_path": f"/scan-images/original/{filename_orig}",
        "annotated_image_path": f"/scan-images/annotated/{filename_annot}",
        "bounding_boxes": final_detections,
        "detecting_model": top_model_name,
        "symptoms": guidance["symptoms"],
        "causes": guidance["causes"],
        "organic_treatment": guidance["organic_treatment"],
        "chemical_treatment": guidance["chemical_treatment"],
        "fertilizer": guidance["fertilizer"],
        "prevention": guidance["prevention"]
    }


