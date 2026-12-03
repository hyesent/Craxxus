"""OCR via RapidOCR — extract text from images."""

from pathlib import Path

from config import FILES_DIR


MAX_CHARS = 6000

_ocr_engine = None


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _get_engine():
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        raise RuntimeError("rapidocr-onnxruntime not installed")
    _ocr_engine = RapidOCR()
    return _ocr_engine


def ocr_image(path: str) -> dict:
    """Extract text from an image file using OCR."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    if not p.is_file():
        return {"ok": False, "error": f"not a file: {p}"}

    try:
        engine = _get_engine()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}

    try:
        result, _elapse = engine(str(p))
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    if not result:
        return {"ok": True, "path": str(p), "lines": 0,
                "content": "", "note": "no text detected"}

    lines = []
    scores = []
    for item in result:
        # RapidOCR returns [box, text, score]
        try:
            text = item[1]
            score = float(item[2]) if len(item) > 2 else 0.0
        except Exception:
            continue
        if text:
            lines.append(text)
            scores.append(score)

    content = "\n".join(lines)
    truncated = len(content) > MAX_CHARS

    return {
        "ok": True,
        "path": str(p),
        "lines": len(lines),
        "avg_confidence": round(sum(scores) / len(scores), 3) if scores else 0.0,
        "truncated": truncated,
        "content": content[:MAX_CHARS],
    }


TOOLS = {
    "ocr_image": {
        "fn": ocr_image,
        "schema": {
            "name": "ocr_image",
            "description": (
                "Extract text from an image file (PNG, JPG, etc) using OCR. "
                "Use when the user gives you an image and asks what it says, "
                "or asks you to read/transcribe a screenshot or scanned document. "
                "Returns the extracted text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the image."},
                },
                "required": ["path"],
            },
        },
    },
}