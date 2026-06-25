import importlib.util
import os
import tempfile
import threading

from PIL import Image, ImageEnhance, ImageFilter, ImageOps


_OCR_LOCK = threading.Lock()
_PADDLE_PREDICT_LOCK = threading.Lock()
_OCR_CACHE = {}


def is_paddleocr_installed():
    return importlib.util.find_spec("paddleocr") is not None


def normalize_paddle_lang(value):
    value = (value or "ch").lower()
    if value in {"en", "english"}:
        return "en"
    return "ch"


def get_paddle_ocr(lang="ch"):
    lang = normalize_paddle_lang(lang)
    with _OCR_LOCK:
        if lang not in _OCR_CACHE:
            from paddleocr import PaddleOCR

            _OCR_CACHE[lang] = PaddleOCR(
                lang=lang,
                use_doc_orientation_classify=os.environ.get("PADDLEOCR_DOC_ORIENTATION", "true").lower() == "true",
                use_doc_unwarping=os.environ.get("PADDLEOCR_DOC_UNWARPING", "false").lower() == "true",
                use_textline_orientation=os.environ.get("PADDLEOCR_TEXTLINE_ORIENTATION", "true").lower() == "true",
            )
        return _OCR_CACHE[lang]


def prepare_image_for_paddle(image):
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")

    max_side = max(image.size)
    if max_side < 1800:
        scale = min(3.0, 1800 / max_side)
        image = image.resize((int(image.width * scale), int(image.height * scale)), Image.Resampling.LANCZOS)

    image = ImageOps.grayscale(image)
    image = ImageEnhance.Contrast(image).enhance(1.35)
    image = ImageEnhance.Sharpness(image).enhance(1.2)
    image = image.filter(ImageFilter.MedianFilter(size=3))
    return image.convert("RGB")


def _as_result_dict(result):
    if isinstance(result, dict):
        return result.get("res", result)

    for attr in ("json", "res"):
        value = getattr(result, attr, None)
        if callable(value):
            try:
                value = value()
            except TypeError:
                continue
        if isinstance(value, dict):
            return value.get("res", value)

    to_dict = getattr(result, "to_dict", None)
    if callable(to_dict):
        value = to_dict()
        if isinstance(value, dict):
            return value.get("res", value)

    return {}


def _extract_lines_from_dict(data):
    texts = data.get("rec_texts") or data.get("texts") or []
    scores = data.get("rec_scores") or data.get("scores") or []
    polys = data.get("rec_polys")
    if polys is None:
        polys = data.get("dt_polys") or []
    boxes = data.get("rec_boxes")
    if boxes is None:
        boxes = []
    lines = []
    for index, text in enumerate(texts):
        if not text:
            continue
        score = None
        if index < len(scores):
            try:
                score = float(scores[index])
            except (TypeError, ValueError):
                score = None
        line = {"text": str(text), "score": score}
        if index < len(polys):
            line["polygon"] = _as_plain_points(polys[index])
        if index < len(boxes):
            line["box"] = _as_plain_box(boxes[index])
        lines.append(line)
    return lines


def _extract_legacy_lines(result):
    lines = []
    if not isinstance(result, list):
        return lines
    pages = result if result and isinstance(result[0], list) else [result]
    for page in pages:
        for item in page or []:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            payload = item[1]
            if isinstance(payload, (list, tuple)) and payload:
                text = payload[0]
                score = payload[1] if len(payload) > 1 else None
                lines.append({
                    "text": str(text),
                    "score": float(score) if score is not None else None,
                    "polygon": _as_plain_points(item[0]),
                })
    return lines


def _as_plain_points(value):
    if value is None:
        return None
    if hasattr(value, "tolist"):
        value = value.tolist()
    points = []
    for point in value:
        if hasattr(point, "tolist"):
            point = point.tolist()
        if isinstance(point, (list, tuple)) and len(point) >= 2:
            points.append([float(point[0]), float(point[1])])
    return points or None


def _as_plain_box(value):
    if value is None:
        return None
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, (list, tuple)) and len(value) >= 4:
        return [float(value[0]), float(value[1]), float(value[2]), float(value[3])]
    return None


def paddle_image_to_text(image, lang="ch"):
    if not is_paddleocr_installed():
        raise RuntimeError("PaddleOCR is not installed in this runtime.")

    prepared = prepare_image_for_paddle(image)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
        temp_path = temp_file.name
    try:
        prepared.save(temp_path)
        with _PADDLE_PREDICT_LOCK:
            ocr = get_paddle_ocr(lang)
            if hasattr(ocr, "predict"):
                raw_result = ocr.predict(temp_path)
            else:
                raw_result = ocr.ocr(temp_path, cls=True)

        lines = []
        if isinstance(raw_result, list):
            for item in raw_result:
                data = _as_result_dict(item)
                if data:
                    lines.extend(_extract_lines_from_dict(data))
                else:
                    lines.extend(_extract_legacy_lines(item))
        else:
            data = _as_result_dict(raw_result)
            lines.extend(_extract_lines_from_dict(data))

        if not lines:
            lines.extend(_extract_legacy_lines(raw_result))

        text = "\n".join(line["text"] for line in lines if line.get("text"))
        scored = [line["score"] for line in lines if line.get("score") is not None]
        average_score = sum(scored) / len(scored) if scored else None
        return {
            "text": text,
            "lines": lines,
            "averageScore": average_score,
            "imageSize": prepared.size,
        }
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass


def write_paddle_searchable_pdf_from_image_paths(image_paths, output_path, lang="ch", dpi=300, progress_callback=None):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    _register_pdf_font(pdfmetrics, UnicodeCIDFont)
    pdf = canvas.Canvas(output_path)
    total = len(image_paths)

    for index, image_path in enumerate(image_paths, start=1):
        with Image.open(image_path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
            _draw_searchable_image_page(pdf, image, lang, dpi)
        if progress_callback:
            progress_callback(index, total)

    pdf.save()


def write_paddle_searchable_pdf_from_pdf(input_path, output_path, lang="ch", dpi=300, progress_callback=None):
    import pypdfium2 as pdfium
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    _register_pdf_font(pdfmetrics, UnicodeCIDFont)
    source = pdfium.PdfDocument(input_path)
    pdf = canvas.Canvas(output_path)
    total = len(source)
    scale = dpi / 72.0

    try:
        for index in range(total):
            page = source[index]
            width_pt, height_pt = page.get_size()
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().convert("RGB")
            _draw_searchable_image_page(pdf, image, lang, dpi, page_size=(width_pt, height_pt))
            if progress_callback:
                progress_callback(index + 1, total)
    finally:
        source.close()

    pdf.save()


def _register_pdf_font(pdfmetrics, unicode_cid_font):
    try:
        pdfmetrics.registerFont(unicode_cid_font("STSong-Light"))
    except Exception:
        pass


def _draw_searchable_image_page(pdf, image, lang, dpi, page_size=None):
    from reportlab.lib.utils import ImageReader

    image_width, image_height = image.size
    if page_size:
        page_width, page_height = page_size
    else:
        page_width = image_width / dpi * 72.0
        page_height = image_height / dpi * 72.0

    pdf.setPageSize((page_width, page_height))
    pdf.drawImage(ImageReader(image), 0, 0, width=page_width, height=page_height)

    result = paddle_image_to_text(image, lang=lang)
    ocr_width, ocr_height = result.get("imageSize") or image.size
    for line in result["lines"]:
        _draw_invisible_text_line(pdf, line, ocr_width, ocr_height, page_width, page_height)

    pdf.showPage()


def _draw_invisible_text_line(pdf, line, ocr_width, ocr_height, page_width, page_height):
    text = (line.get("text") or "").strip()
    if not text:
        return

    box = _line_box(line)
    if not box:
        return

    x0, y0, x1, y1 = box
    x = x0 / ocr_width * page_width
    y_top = y0 / ocr_height * page_height
    y_bottom = y1 / ocr_height * page_height
    height = max(4.0, y_bottom - y_top)
    y = page_height - y_bottom + max(1.0, height * 0.12)
    font_size = max(4.0, min(36.0, height * 0.88))

    text_object = pdf.beginText()
    text_object.setTextRenderMode(3)
    text_object.setTextOrigin(x, y)
    try:
        text_object.setFont("STSong-Light", font_size)
    except Exception:
        text_object.setFont("Helvetica", font_size)
    text_object.textLine(text)
    pdf.drawText(text_object)


def _line_box(line):
    if line.get("box"):
        x0, y0, x1, y1 = line["box"]
        return x0, y0, x1, y1
    points = line.get("polygon") or []
    if not points:
        return None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return min(xs), min(ys), max(xs), max(ys)
