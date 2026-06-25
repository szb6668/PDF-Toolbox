import base64
import json
import os
import urllib.error
import urllib.request


PADDLEOCR_VL_URL = os.environ.get("PADDLEOCR_VL_URL", "http://paddleocr-vl:8080").rstrip("/")
PADDLEOCR_VL_TIMEOUT = int(os.environ.get("PADDLEOCR_VL_TIMEOUT", "3600"))


def paddleocr_vl_health(timeout=5):
    try:
        with urllib.request.urlopen(f"{PADDLEOCR_VL_URL}/health", timeout=timeout) as response:
            return {
                "available": 200 <= response.status < 300,
                "url": PADDLEOCR_VL_URL,
            }
    except Exception as exc:
        return {
            "available": False,
            "url": PADDLEOCR_VL_URL,
            "error": str(exc),
        }


def parse_document(path, file_type=None):
    if file_type is None:
        file_type = 0 if path.lower().endswith(".pdf") else 1

    with open(path, "rb") as source:
        encoded = base64.b64encode(source.read()).decode("ascii")

    payload = {
        "file": encoded,
        "fileType": file_type,
        "returnMarkdownImages": False,
        "visualize": False,
        "restructurePages": file_type == 0,
        "mergeTables": file_type == 0,
        "relevelTitles": file_type == 0,
        "prettifyMarkdown": True,
    }
    response = _post_json("/layout-parsing", payload)
    result = response.get("result") or {}
    pages = result.get("layoutParsingResults") or []
    if not pages:
        raise RuntimeError("PaddleOCR-VL returned no layout parsing results.")

    markdown_parts = []
    for page in pages:
        markdown = page.get("markdown") or {}
        text = markdown.get("text")
        if text:
            markdown_parts.append(text.strip())

    return {
        "markdown": "\n\n".join(part for part in markdown_parts if part),
        "pages": pages,
        "pageCount": len(pages),
        "raw": response,
    }


def save_parse_artifacts(result, output_dir, stem):
    os.makedirs(output_dir, exist_ok=True)
    markdown_name = f"{stem}.paddleocr-vl.md"
    json_name = f"{stem}.paddleocr-vl.json"
    markdown_path = os.path.join(output_dir, markdown_name)
    json_path = os.path.join(output_dir, json_name)

    with open(markdown_path, "w", encoding="utf-8", newline="\n") as target:
        target.write(result.get("markdown") or "")
        target.write("\n")

    with open(json_path, "w", encoding="utf-8", newline="\n") as target:
        json.dump(result.get("raw") or {}, target, ensure_ascii=False, indent=2)
        target.write("\n")

    return [
        {"name": markdown_name, "path": markdown_path, "type": "markdown"},
        {"name": json_name, "path": json_path, "type": "json"},
    ]


def _post_json(path, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{PADDLEOCR_VL_URL}{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=PADDLEOCR_VL_TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"PaddleOCR-VL HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"PaddleOCR-VL service is unavailable at {PADDLEOCR_VL_URL}: {exc}") from exc

    if data.get("errorCode") not in (None, 0):
        raise RuntimeError(data.get("errorMsg") or "PaddleOCR-VL request failed.")
    return data
