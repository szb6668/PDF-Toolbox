import base64
import io
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile

import pytesseract
from flask import Flask, jsonify, render_template, request, send_from_directory
from PIL import Image
from PyPDF2 import PdfMerger


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

WORK_DIR = os.environ.get("OCR_WORK_DIR", "/tmp/workspace")
JOB_DIR = os.path.join(WORK_DIR, "jobs")
LOCAL_INPUT = os.environ.get("OCR_INPUT_DIR", "/app/input")
LOCAL_OUTPUT = os.environ.get("OCR_OUTPUT_DIR", "/app/output")

for directory in (WORK_DIR, JOB_DIR, LOCAL_INPUT, LOCAL_OUTPUT):
    os.makedirs(directory, exist_ok=True)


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
            run_command(build_ocr_command(input_path, output_path, optimize, text_mode))
            results.append({
                "name": output_name,
                "status": "ok",
                "download": f"/download/job/{job_id}/{output_name}",
            })
        except subprocess.CalledProcessError as exc:
            results.append({
                "name": source_name,
                "status": "failed",
                "error": exc.stderr or str(exc),
            })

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
            run_command(build_ocr_command(input_path, output_path, optimize, text_mode))
            results.append({"name": filename, "status": "ok", "download": f"/download/local/{output_name}"})
        except subprocess.CalledProcessError as exc:
            results.append({"name": filename, "status": "failed", "error": exc.stderr or str(exc)})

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

    started = time.time()
    results = []
    for file in files:
        name = safe_name(file.filename, "image")
        try:
            image_bytes = file.read()
            image = Image.open(io.BytesIO(image_bytes))
            text = pytesseract.image_to_string(image, lang="chi_sim+eng")
            preview = base64.b64encode(image_bytes).decode("utf-8")
            results.append({
                "name": name,
                "status": "ok",
                "text": text,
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
    started = time.time()

    try:
        if use_ocr:
            save_images_as_pdf(files, base_pdf_path)
            run_command(build_ocr_command(base_pdf_path, output_path, optimize, "force"))
        else:
            save_images_as_pdf(files, output_path)
    except subprocess.CalledProcessError as exc:
        return response_error(exc.stderr or str(exc), 500)
    finally:
        if os.path.exists(base_pdf_path):
            os.remove(base_pdf_path)

    return jsonify({
        "ok": True,
        "seconds": round(time.time() - started, 1),
        "download": f"/download/job/{job_id}/{output_name}",
        "name": output_name,
    })


@app.post("/api/merge")
def merge_documents():
    files = request.files.getlist("files")
    if not files:
        return response_error("请先选择 PDF 或 PPT 文件。")

    use_ocr = request.form.get("use_ocr") == "true"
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
            run_command(["ocrmypdf", "-l", "chi_sim+eng", "--force-ocr", pre_ocr_output, output_path])
        else:
            shutil.copy(pre_ocr_output, output_path)

        return jsonify({
            "ok": True,
            "seconds": round(time.time() - started, 1),
            "summary": {"total": len(files), "merged": appended, "skipped": skipped},
            "download": f"/download/job/{job_id}/{output_name}",
            "name": output_name,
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
