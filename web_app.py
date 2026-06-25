import base64
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile

import pytesseract
from flask import Flask, jsonify, render_template, request, send_from_directory
from PIL import Image
from PyPDF2 import PdfMerger

from paddle_ocr_engine import (
    is_paddleocr_installed,
    paddle_image_to_text,
    write_paddle_searchable_pdf_from_image_paths,
    write_paddle_searchable_pdf_from_pdf,
)
from paddleocr_vl_client import (
    paddleocr_vl_health,
    parse_document,
    save_parse_artifacts,
)


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

WORK_DIR = os.environ.get("OCR_WORK_DIR", "/tmp/workspace")
JOB_DIR = os.path.join(WORK_DIR, "jobs")
LOCAL_INPUT = os.environ.get("OCR_INPUT_DIR", "/app/input")
LOCAL_OUTPUT = os.environ.get("OCR_OUTPUT_DIR", "/app/output")
ASYNC_JOBS = {}
ASYNC_JOBS_LOCK = threading.Lock()

for directory in (WORK_DIR, JOB_DIR, LOCAL_INPUT, LOCAL_OUTPUT):
    os.makedirs(directory, exist_ok=True)


@app.before_request
def handle_cors_preflight():
    if request.method == "OPTIONS":
        return "", 204


@app.after_request
def add_local_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = request.headers.get("Origin", "*")
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With"
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    response.headers["Vary"] = "Origin"
    return response


def safe_name(filename, fallback="file"):
    name = os.path.basename(filename or fallback).replace("\\", "_").replace("/", "_")
    name = re.sub(r"[\x00-\x1f]+", "_", name).strip(" .")
    return name or fallback


def file_size_label(size_bytes):
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024


def new_job_dir():
    job_id = uuid.uuid4().hex
    path = os.path.join(JOB_DIR, job_id)
    os.makedirs(path, exist_ok=True)
    return job_id, path


def build_ocr_command(input_path, output_path, optimize_level, text_mode):
    cmd = ["ocrmypdf", "-l", "chi_sim+eng", "--optimize", str(optimize_level)]
    if text_mode == "skip":
        cmd.append("--skip-text")
    elif text_mode == "redo":
        cmd.append("--redo-ocr")
    elif text_mode == "force":
        cmd.extend(["--force-ocr", "--oversample", "300"])
    cmd.extend([input_path, output_path])
    return cmd


def run_command(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def normalize_ocr_engine(value):
    if value == "paddle_vl" and os.environ.get("PADDLEOCR_VL_DISABLED", "").lower() in {"1", "true", "yes"}:
        return "paddle"
    if value in {"paddle", "paddle_vl"}:
        return value
    return "tesseract"


def normalize_paddle_lang(value):
    return "en" if value == "en" else "ch"


def run_pdf_ocr(input_path, output_path, optimize, text_mode, engine="tesseract", paddle_lang="ch"):
    engine = normalize_ocr_engine(engine)
    artifacts = []
    if engine == "paddle_vl":
        parsed = parse_document(input_path, file_type=0)
        stem = os.path.splitext(os.path.basename(output_path))[0]
        artifacts = save_parse_artifacts(parsed, os.path.dirname(output_path), stem)
        write_paddle_searchable_pdf_from_pdf(input_path, output_path, lang=normalize_paddle_lang(paddle_lang))
    elif engine == "paddle":
        write_paddle_searchable_pdf_from_pdf(input_path, output_path, lang=normalize_paddle_lang(paddle_lang))
    else:
        run_command(build_ocr_command(input_path, output_path, optimize, text_mode))
    return artifacts


def run_image_paths_to_pdf(image_paths, output_path, optimize, use_ocr, engine="tesseract", paddle_lang="ch"):
    if not use_ocr:
        save_image_paths_as_pdf(image_paths, output_path)
        return []

    engine = normalize_ocr_engine(engine)
    artifacts = []
    if engine == "paddle_vl":
        vl_source_path = os.path.join(os.path.dirname(output_path), "paddleocr_vl_source.pdf")
        try:
            save_image_paths_as_pdf(image_paths, vl_source_path)
            parsed = parse_document(vl_source_path, file_type=0)
            stem = os.path.splitext(os.path.basename(output_path))[0]
            artifacts = save_parse_artifacts(parsed, os.path.dirname(output_path), stem)
        finally:
            if os.path.exists(vl_source_path):
                os.remove(vl_source_path)

    if engine in {"paddle", "paddle_vl"}:
        write_paddle_searchable_pdf_from_image_paths(
            image_paths,
            output_path,
            lang=normalize_paddle_lang(paddle_lang),
        )
        return artifacts

    base_pdf_path = os.path.join(os.path.dirname(output_path), "image_pages.pdf")
    try:
        save_image_paths_as_pdf(image_paths, base_pdf_path)
        run_command(build_ocr_command(base_pdf_path, output_path, optimize, "force"))
    finally:
        if os.path.exists(base_pdf_path):
            os.remove(base_pdf_path)
    return artifacts


def artifact_downloads(artifacts, url_prefix):
    return [
        {
            "name": item["name"],
            "type": item["type"],
            "download": f"{url_prefix}/{item['name']}",
        }
        for item in artifacts
    ]


def build_result_bundle(output_path, artifacts):
    if not artifacts:
        return None

    output_dir = os.path.dirname(output_path)
    stem = os.path.splitext(os.path.basename(output_path))[0]
    bundle_name = f"{stem}.paddleocr-vl.zip"
    bundle_path = os.path.join(output_dir, bundle_name)
    with zipfile.ZipFile(bundle_path, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(output_path, os.path.basename(output_path))
        for artifact in artifacts:
            bundle.write(artifact["path"], artifact["name"])
    return {"name": bundle_name, "path": bundle_path}


def save_uploaded_images(files, job_path):
    image_paths = []
    for index, file in enumerate(files, start=1):
        ext = os.path.splitext(safe_name(file.filename, f"page_{index}.png"))[1].lower()
        if ext not in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}:
            ext = ".png"
        image_path = os.path.join(job_path, f"page_{index:04d}{ext}")
        file.save(image_path)
        image_paths.append(image_path)
    return image_paths


def save_images_as_pdf(files, output_path):
    images = []
    first_image = None
    for index, file in enumerate(files):
        image = Image.open(file.stream)
        if image.mode != "RGB":
            image = image.convert("RGB")
        if index == 0:
            first_image = image
        else:
            images.append(image)
    if not first_image:
        raise ValueError("No images were provided.")
    first_image.save(output_path, "PDF", resolution=100.0, save_all=True, append_images=images)


def save_image_paths_as_pdf(image_paths, output_path):
    images = []
    first_image = None
    for index, image_path in enumerate(image_paths):
        image = Image.open(image_path)
        if image.mode != "RGB":
            image = image.convert("RGB")
        if index == 0:
            first_image = image
        else:
            images.append(image)
    if not first_image:
        raise ValueError("No images were provided.")
    first_image.save(output_path, "PDF", resolution=100.0, save_all=True, append_images=images)


def update_async_job(job_id, **changes):
    with ASYNC_JOBS_LOCK:
        job = ASYNC_JOBS.setdefault(job_id, {})
        job.update(changes)
        job["updatedAt"] = time.time()


def read_async_job(job_id):
    with ASYNC_JOBS_LOCK:
        job = ASYNC_JOBS.get(job_id)
        return dict(job) if job else None


def run_image_pdf_job(job_id, image_paths, output_path, output_name, optimize, use_ocr, engine, paddle_lang):
    started = time.time()
    try:
        update_async_job(job_id, status="running", progress=35, message="正在合成图片 PDF")
        update_async_job(job_id, status="running", progress=50, message="正在执行 OCR 与生成 PDF")
        artifacts = run_image_paths_to_pdf(image_paths, output_path, optimize, use_ocr, engine, paddle_lang)
        bundle = build_result_bundle(output_path, artifacts)
        url_prefix = f"/download/job/{job_id}"

        update_async_job(
            job_id,
            status="done",
            progress=100,
            message="处理完成",
            download=f"/download/job/{job_id}/{output_name}",
            name=output_name,
            engine=engine,
            artifacts=artifact_downloads(artifacts, url_prefix),
            bundle=f"{url_prefix}/{bundle['name']}" if bundle else None,
            seconds=round(time.time() - started, 1),
        )
    except subprocess.CalledProcessError as exc:
        update_async_job(
            job_id,
            status="failed",
            progress=100,
            message="OCR 处理失败",
            error=exc.stderr or str(exc),
            seconds=round(time.time() - started, 1),
        )
    except Exception as exc:
        update_async_job(
            job_id,
            status="failed",
            progress=100,
            message="处理失败",
            error=str(exc),
            seconds=round(time.time() - started, 1),
        )
    finally:
        for image_path in image_paths:
            try:
                os.remove(image_path)
            except OSError:
                pass


def response_error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def summarize_files(files):
    return {
        "count": len(files),
        "size": file_size_label(sum(item.get("size", 0) for item in files)),
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    paddleocr_vl_disabled = os.environ.get("PADDLEOCR_VL_DISABLED", "").lower() in {"1", "true", "yes"}
    return jsonify({
        "ok": True,
        "service": "LocalOCR Studio",
        "paddleocr": {"installed": is_paddleocr_installed()},
        "paddleocrVl": (
            {"available": False, "disabled": True}
            if paddleocr_vl_disabled
            else paddleocr_vl_health()
        ),
    })


@app.get("/download/job/<job_id>/<path:filename>")
def download_job_file(job_id, filename):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        return response_error("Invalid job id.", 404)
    return send_from_directory(os.path.join(JOB_DIR, job_id), safe_name(filename), as_attachment=True)


@app.get("/download/local/<path:filename>")
def download_local_file(filename):
    return send_from_directory(LOCAL_OUTPUT, safe_name(filename), as_attachment=True)


@app.post("/api/pdf/upload")
def upload_pdf_ocr():
    files = request.files.getlist("files")
    if not files:
        return response_error("请先选择 PDF 文件。")

    optimize = request.form.get("optimize", "1")
    text_mode = request.form.get("text_mode", "skip")
    engine = normalize_ocr_engine(request.form.get("engine", "tesseract"))
    paddle_lang = normalize_paddle_lang(request.form.get("paddle_lang", "ch"))
    job_id, job_path = new_job_dir()
    started = time.time()
    results = []

    for index, file in enumerate(files, start=1):
        source_name = safe_name(file.filename, f"upload_{index}.pdf")
        input_path = os.path.join(job_path, f"IN_{source_name}")
        output_name = f"OCR_{source_name}"
        output_path = os.path.join(job_path, output_name)
        file.save(input_path)

        try:
            artifacts = run_pdf_ocr(input_path, output_path, optimize, text_mode, engine, paddle_lang)
            bundle = build_result_bundle(output_path, artifacts)
            url_prefix = f"/download/job/{job_id}"
            item = {
                "name": output_name,
                "status": "ok",
                "engine": engine,
                "download": f"{url_prefix}/{output_name}",
                "artifacts": artifact_downloads(artifacts, url_prefix),
            }
            if bundle:
                item["bundle"] = f"{url_prefix}/{bundle['name']}"
            results.append(item)
        except subprocess.CalledProcessError as exc:
            results.append({
                "name": source_name,
                "status": "failed",
                "error": exc.stderr or str(exc),
            })
        except Exception as exc:
            results.append({"name": source_name, "status": "failed", "error": str(exc)})

    ok_count = sum(1 for item in results if item["status"] == "ok")
    zip_download = None
    if ok_count > 1:
        zip_name = "All_OCR_Documents.zip"
        with zipfile.ZipFile(os.path.join(job_path, zip_name), "w", zipfile.ZIP_DEFLATED) as zip_file:
            for item in results:
                if item["status"] == "ok":
                    zip_file.write(os.path.join(job_path, item["name"]), item["name"])
        zip_download = f"/download/job/{job_id}/{zip_name}"

    return jsonify({
        "ok": True,
        "seconds": round(time.time() - started, 1),
        "summary": {"total": len(files), "ok": ok_count, "failed": len(files) - ok_count},
        "results": results,
        "zip": zip_download,
    })


@app.get("/api/local/files")
def local_files():
    pdfs = []
    for filename in sorted(os.listdir(LOCAL_INPUT)):
        if not filename.lower().endswith(".pdf"):
            continue
        input_path = os.path.join(LOCAL_INPUT, filename)
        output_name = f"OCR_{filename}"
        pdfs.append({
            "name": filename,
            "size": os.path.getsize(input_path),
            "sizeLabel": file_size_label(os.path.getsize(input_path)),
            "done": os.path.exists(os.path.join(LOCAL_OUTPUT, output_name)),
            "download": f"/download/local/{output_name}",
        })
    return jsonify({"ok": True, "files": pdfs, "summary": summarize_files(pdfs)})


@app.post("/api/local/process")
def process_local_files():
    data = request.get_json(silent=True) or {}
    optimize = data.get("optimize", "1")
    text_mode = data.get("textMode", "skip")
    engine = normalize_ocr_engine(data.get("engine", "tesseract"))
    paddle_lang = normalize_paddle_lang(data.get("paddleLang", "ch"))
    skip_existing = bool(data.get("skipExisting", True))
    started = time.time()
    results = []

    valid_pdfs = [f for f in sorted(os.listdir(LOCAL_INPUT)) if f.lower().endswith(".pdf")]
    for filename in valid_pdfs:
        output_name = f"OCR_{filename}"
        input_path = os.path.join(LOCAL_INPUT, filename)
        output_path = os.path.join(LOCAL_OUTPUT, output_name)

        if skip_existing and os.path.exists(output_path):
            results.append({"name": filename, "status": "skipped", "download": f"/download/local/{output_name}"})
            continue

        try:
            artifacts = run_pdf_ocr(input_path, output_path, optimize, text_mode, engine, paddle_lang)
            bundle = build_result_bundle(output_path, artifacts)
            results.append({
                "name": filename,
                "status": "ok",
                "engine": engine,
                "download": f"/download/local/{output_name}",
                "artifacts": artifact_downloads(artifacts, "/download/local"),
                "bundle": f"/download/local/{bundle['name']}" if bundle else None,
            })
        except subprocess.CalledProcessError as exc:
            results.append({"name": filename, "status": "failed", "error": exc.stderr or str(exc)})
        except Exception as exc:
            results.append({"name": filename, "status": "failed", "error": str(exc)})

    return jsonify({
        "ok": True,
        "seconds": round(time.time() - started, 1),
        "summary": {
            "total": len(valid_pdfs),
            "ok": sum(1 for item in results if item["status"] == "ok"),
            "failed": sum(1 for item in results if item["status"] == "failed"),
            "skipped": sum(1 for item in results if item["status"] == "skipped"),
        },
        "results": results,
    })


@app.post("/api/image/ocr")
def image_ocr():
    files = request.files.getlist("files")
    if not files:
        return response_error("请先选择图片。")

    engine = normalize_ocr_engine(request.form.get("engine", "tesseract"))
    paddle_lang = normalize_paddle_lang(request.form.get("paddle_lang", "ch"))
    started = time.time()
    results = []
    for file in files:
        name = safe_name(file.filename, "image")
        try:
            image_bytes = file.read()
            image = Image.open(io.BytesIO(image_bytes))
            paddle_meta = None
            vl_meta = None
            if engine == "paddle_vl":
                suffix = os.path.splitext(name)[1] or ".png"
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                    temp_path = temp_file.name
                    temp_file.write(image_bytes)
                try:
                    parsed = parse_document(temp_path, file_type=1)
                finally:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
                text = parsed["markdown"]
                vl_meta = {"pageCount": parsed["pageCount"]}
            elif engine == "paddle":
                paddle_result = paddle_image_to_text(image, lang=paddle_lang)
                text = paddle_result["text"]
                paddle_meta = {
                    "averageScore": paddle_result["averageScore"],
                    "lineCount": len(paddle_result["lines"]),
                }
            else:
                text = pytesseract.image_to_string(image, lang="chi_sim+eng")
            preview = base64.b64encode(image_bytes).decode("utf-8")
            results.append({
                "name": name,
                "status": "ok",
                "engine": engine,
                "text": text,
                "paddle": paddle_meta,
                "paddleVl": vl_meta,
                "preview": preview,
                "mime": file.mimetype or "image/png",
            })
        except Exception as exc:
            results.append({"name": name, "status": "failed", "error": str(exc)})

    return jsonify({
        "ok": True,
        "seconds": round(time.time() - started, 1),
        "summary": {"total": len(files), "ok": sum(1 for item in results if item["status"] == "ok")},
        "results": results,
    })


@app.post("/api/image/pdf")
def images_to_pdf():
    files = request.files.getlist("files")
    if not files:
        return response_error("请先选择图片。")

    use_ocr = request.form.get("use_ocr") == "true"
    output_name = safe_name(request.form.get("output_name"), "images_merged.pdf")
    if not output_name.lower().endswith(".pdf"):
        output_name += ".pdf"

    job_id, job_path = new_job_dir()
    output_path = os.path.join(job_path, output_name)
    base_pdf_path = os.path.join(job_path, "image_pages.pdf")
    optimize = request.form.get("optimize", "1")
    engine = normalize_ocr_engine(request.form.get("engine", "tesseract"))
    paddle_lang = normalize_paddle_lang(request.form.get("paddle_lang", "ch"))
    started = time.time()
    image_paths = []

    try:
        artifacts = []
        if use_ocr and engine in {"paddle", "paddle_vl"}:
            image_paths = save_uploaded_images(files, job_path)
            artifacts = run_image_paths_to_pdf(image_paths, output_path, optimize, True, engine, paddle_lang)
        elif use_ocr:
            save_images_as_pdf(files, base_pdf_path)
            run_command(build_ocr_command(base_pdf_path, output_path, optimize, "force"))
        else:
            save_images_as_pdf(files, output_path)
    except subprocess.CalledProcessError as exc:
        return response_error(exc.stderr or str(exc), 500)
    except Exception as exc:
        return response_error(str(exc), 500)
    finally:
        if os.path.exists(base_pdf_path):
            os.remove(base_pdf_path)
        for image_path in image_paths:
            try:
                os.remove(image_path)
            except OSError:
                pass

    bundle = build_result_bundle(output_path, artifacts)
    url_prefix = f"/download/job/{job_id}"
    return jsonify({
        "ok": True,
        "seconds": round(time.time() - started, 1),
        "download": f"{url_prefix}/{output_name}",
        "name": output_name,
        "engine": engine,
        "artifacts": artifact_downloads(artifacts, url_prefix),
        "bundle": f"{url_prefix}/{bundle['name']}" if bundle else None,
    })


@app.post("/api/image/pdf/job")
def start_images_to_pdf_job():
    files = request.files.getlist("files")
    if not files:
        return response_error("请先选择图片。")

    use_ocr = request.form.get("use_ocr") == "true"
    output_name = safe_name(request.form.get("output_name"), "images_merged.pdf")
    if not output_name.lower().endswith(".pdf"):
        output_name += ".pdf"

    optimize = request.form.get("optimize", "1")
    if optimize not in {"0", "1", "2", "3"}:
        optimize = "1"
    engine = normalize_ocr_engine(request.form.get("engine", "tesseract"))
    paddle_lang = normalize_paddle_lang(request.form.get("paddle_lang", "ch"))

    job_id, job_path = new_job_dir()
    output_path = os.path.join(job_path, output_name)
    image_paths = save_uploaded_images(files, job_path)

    update_async_job(
        job_id,
        ok=True,
        status="queued",
        progress=25,
        message="已接收图片，等待处理",
        name=output_name,
    )
    thread = threading.Thread(
        target=run_image_pdf_job,
        args=(job_id, image_paths, output_path, output_name, optimize, use_ocr, engine, paddle_lang),
        daemon=True,
    )
    thread.start()

    return jsonify({
        "ok": True,
        "job_id": job_id,
        "status": f"/api/image/pdf/job/{job_id}",
    })


@app.get("/api/image/pdf/job/<job_id>")
def get_images_to_pdf_job(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        return response_error("Invalid job id.", 404)

    job = read_async_job(job_id)
    if not job:
        return response_error("Job not found.", 404)

    return jsonify({"ok": True, "job_id": job_id, **job})


@app.post("/api/merge")
def merge_documents():
    files = request.files.getlist("files")
    if not files:
        return response_error("请先选择 PDF 或 PPT 文件。")

    use_ocr = request.form.get("use_ocr") == "true"
    engine = normalize_ocr_engine(request.form.get("engine", "tesseract"))
    paddle_lang = normalize_paddle_lang(request.form.get("paddle_lang", "ch"))
    output_name = safe_name(request.form.get("output_name"), "merged_document.pdf")
    if not output_name.lower().endswith(".pdf"):
        output_name += ".pdf"

    job_id, job_path = new_job_dir()
    output_path = os.path.join(job_path, output_name)
    pre_ocr_output = os.path.join(job_path, "pre_ocr_merged.pdf")
    started = time.time()
    merger = PdfMerger()
    temp_files = []
    appended = 0
    skipped = 0
    ppt_app = None

    try:
        has_ppt = any(file.filename.lower().endswith((".ppt", ".pptx")) for file in files)
        if has_ppt and sys.platform == "win32":
            try:
                import comtypes.client
                import pythoncom

                pythoncom.CoInitialize()
                ppt_app = comtypes.client.CreateObject("PowerPoint.Application")
                ppt_app.Visible = 1
            except Exception:
                ppt_app = None

        for index, file in enumerate(files):
            ext = os.path.splitext(file.filename)[1].lower()
            source_path = os.path.join(job_path, f"upload_{index}{ext}")
            file.save(source_path)
            temp_files.append(source_path)

            if ext in (".ppt", ".pptx"):
                if not ppt_app:
                    skipped += 1
                    continue
                tmp_pdf = os.path.join(job_path, f"conv_{index}.pdf")
                temp_files.append(tmp_pdf)
                deck = ppt_app.Presentations.Open(os.path.abspath(source_path), True, False, False)
                try:
                    deck.SaveAs(os.path.abspath(tmp_pdf), 32)
                finally:
                    deck.Close()
                merger.append(tmp_pdf)
                appended += 1
            elif ext == ".pdf":
                merger.append(source_path)
                appended += 1
            else:
                skipped += 1

        if appended == 0:
            return response_error("没有可合并的 PDF。Docker/Linux 环境下会跳过 PPT，请上传 PDF 后再试。")

        merger.write(pre_ocr_output)
        merger.close()

        if use_ocr:
            artifacts = run_pdf_ocr(pre_ocr_output, output_path, "1", "force", engine, paddle_lang)
        else:
            shutil.copy(pre_ocr_output, output_path)
            artifacts = []

        bundle = build_result_bundle(output_path, artifacts)
        url_prefix = f"/download/job/{job_id}"

        return jsonify({
            "ok": True,
            "seconds": round(time.time() - started, 1),
            "summary": {"total": len(files), "merged": appended, "skipped": skipped},
            "download": f"{url_prefix}/{output_name}",
            "name": output_name,
            "engine": engine if use_ocr else None,
            "artifacts": artifact_downloads(artifacts, url_prefix),
            "bundle": f"{url_prefix}/{bundle['name']}" if bundle else None,
        })
    finally:
        try:
            merger.close()
        except Exception:
            pass
        if ppt_app:
            try:
                ppt_app.Quit()
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass
        for path in temp_files + [pre_ocr_output]:
            if os.path.exists(path) and path != output_path:
                try:
                    os.remove(path)
                except OSError:
                    pass


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8501)
