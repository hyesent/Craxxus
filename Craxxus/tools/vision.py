"""Object detection — open-vocabulary, free, local."""

from pathlib import Path

from config import FILES_DIR


_MAX_DETECTIONS = 20
_model = None


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _get_model():
    global _model
    if _model is not None:
        return _model
    try:
        from ultralytics import YOLO
        _model = YOLO("yolov8n.pt")
        return _model
    except ImportError:
        raise RuntimeError("ultralytics not installed: pip install ultralytics")


def detect_objects(image_path: str, prompt: str = "") -> dict:
    """Detect objects in an image. If prompt given, filter to those classes."""
    p = _resolve(image_path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        model = _get_model()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}

    try:
        results = model(str(p), verbose=False)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    wanted = set(x.strip().lower() for x in (prompt or "").split(",") if x.strip())

    detections = []
    for r in results:
        names = getattr(r, "names", {}) or {}
        boxes = getattr(r, "boxes", None)
        if boxes is None:
            continue
        for box in boxes:
            try:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                xyxy = [float(x) for x in box.xyxy[0]]
            except Exception:
                continue
            name = names.get(cls_id, str(cls_id))
            if wanted and name.lower() not in wanted:
                continue
            detections.append({
                "label": name,
                "confidence": round(conf, 3),
                "box": xyxy,
            })

    detections.sort(key=lambda d: -d["confidence"])
    detections = detections[:_MAX_DETECTIONS]

    return {
        "ok": True,
        "path": str(p),
        "count": len(detections),
        "filter": prompt or None,
        "detections": detections,
    }


TOOLS = {
    "detect_objects": {"fn": detect_objects, "schema": {"name": "detect_objects", "description": "Detect objects in an image. Optional comma-separated prompt filters labels (e.g. 'person, car').", "parameters": {"type": "object", "properties": {"image_path": {"type": "string"}, "prompt": {"type": "string"}}, "required": ["image_path"]}}},
}