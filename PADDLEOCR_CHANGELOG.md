# PaddleOCR Change Log

Created: 2026-06-10

This file records the PaddleOCR additions so they can be removed cleanly if the
new engine does not improve recognition enough.

## Backup

- Before editing, Codex copied the touched files into
  `.codex-change-backups/paddleocr-20260610-222048/`.
- That backup contains the pre-change file copies, `git-status-before.txt`, and
  `git-diff-before.patch`.

## Added Files

- `paddle_ocr_engine.py`
  - Lazy-loads PaddleOCR only when the Paddle engine is selected.
  - Caches one PaddleOCR instance per language.
  - Preprocesses images before recognition with EXIF transpose, optional resize,
    grayscale conversion, contrast boost, light sharpening, and median filtering.
  - Extracts text from both PaddleOCR 3.x `predict()` style results and older
    `ocr()` style result lists.

- `PADDLEOCR_CHANGELOG.md`
  - Records this change set and rollback notes.

## Modified Files

- `requirements.txt`
  - Added `paddleocr==3.6.0`.

- `Dockerfile`
  - Added runtime libraries commonly needed by PaddleOCR/OpenCV:
    `libgomp1`, `libglib2.0-0`, and `libgl1`.
  - Installs CPU PaddlePaddle with `paddlepaddle==3.2.0` from PyPI after
    Aliyun mirror downloads stalled in Docker testing.
  - Installs Python requirements from PyPI for the same PaddleOCR reliability
    reason.
  - Copies `paddle_ocr_engine.py` into the image.

- `web_app.py`
  - Imports the PaddleOCR helper.
  - Adds PaddleOCR install status to `/api/health`.
  - Extends `/api/image/ocr` with form fields:
    - `engine=tesseract|paddle`
    - `paddle_lang=ch|en`
  - Keeps Tesseract as the default engine.
  - Returns PaddleOCR metadata when used:
    - selected engine
    - average confidence score when available
    - recognized line count

- `templates/index.html`
  - Adds OCR engine and PaddleOCR language selectors to the image OCR panel.

- `static/app.js`
  - Shows the selected engine and PaddleOCR average score in image OCR results.

## Rollback Notes

To remove this change set, restore the files from
`.codex-change-backups/paddleocr-20260610-222048/`, then delete:

- `paddle_ocr_engine.py`
- `PADDLEOCR_CHANGELOG.md`

The Docker image should then be rebuilt so PaddleOCR and PaddlePaddle are no
longer installed in the runtime image.

## Verification

- `python -m py_compile web_app.py paddle_ocr_engine.py` passed.
- `docker compose build --progress=plain localocr-studio` succeeded after
  switching Paddle installs to PyPI.
- New image ID after the final rebuild: `8b6d5d2159fa`.
- New image size: about `2.07GB`.
- `docker run --rm localocr-studio python -c "from paddleocr import PaddleOCR;
  import paddle; import paddleocr; ..."` confirmed:
  - PaddlePaddle `3.2.0`
  - PaddleOCR `3.6.0`
- `GET http://localhost:8502/api/health` returned
  `paddleocr.installed=true`.
- `POST /api/image/ocr` with `engine=paddle` and a generated test image
  returned `status=ok`, `text="LocalOCR\n123"`, and average score about
  `0.992`.
- `POST /api/image/ocr` without an engine field still used Tesseract and
  returned `status=ok`, `engine="tesseract"`, and text `LocalOCR 123`.

## Full-Service Deployment

Updated: 2026-06-10

Backup for this second deployment:

- `.codex-change-backups/paddleocr-full-service-20260610-232605/`

Additional files changed:

- `paddle_ocr_engine.py`
  - Added PaddleOCR searchable-PDF generation.
  - Renders PDF pages to images with `pypdfium2`.
  - Writes image-backed searchable PDF pages with ReportLab.
  - Adds invisible text lines from PaddleOCR polygons/boxes.

- `requirements.txt`
  - Added `pypdfium2>=4.30.0`.
  - Added `reportlab>=4.2.0`.

- `web_app.py`
  - Added shared OCR engine normalization.
  - Added `run_pdf_ocr()` and `run_image_paths_to_pdf()` routing helpers.
  - Added PaddleOCR engine support to:
    - `/api/pdf/upload`
    - `/api/local/process`
    - `/api/image/pdf`
    - `/api/image/pdf/job`
    - `/api/merge`
  - Kept Tesseract/OCRmyPDF as the default engine.

- `templates/index.html`
  - Added OCR engine and PaddleOCR language controls to:
    - web PDF upload
    - local batch processing
    - image-to-PDF
    - document merge

- `static/app.js`
  - Sends `engine` and `paddleLang` for local batch processing.
  - Shows engine metadata in general result cards.

- `chaoxing_pdf/超星-学习通 PPT 下载器 (独苗纯净版)-7.0.user.js`
  - Added stored settings:
    - `cx_ppt_ocr_engine`
    - `cx_ppt_ocr_paddle_lang`
  - Added OCR Engine and Paddle Lang controls to the userscript panel.
  - Sends `engine` and `paddle_lang` to LocalOCR Studio's image-to-PDF job API.
  - Updated job status messages to display the selected engine.

Full-service verification:

- `python -m py_compile web_app.py paddle_ocr_engine.py` passed.
- `node --check static/app.js` passed.
- `node --check chaoxing_pdf/超星-学习通 PPT 下载器 (独苗纯净版)-7.0.user.js` passed.
- Rebuilt and restarted Docker image `localocr-studio`.
- New image ID after this rebuild: `8cefc89ae9f1`.
- `GET /api/health` returned `paddleocr.installed=true`.
- `POST /api/pdf/upload` with `engine=paddle` returned `status=ok`.
- `POST /api/image/pdf` with `engine=paddle` returned `ok=true`.
- `POST /api/image/pdf/job` with `engine=paddle` returned `status=done`.
- `POST /api/merge` with `engine=paddle` returned `ok=true`.
- `POST /api/local/process` with `engine=paddle` returned `status=ok`.
- Default image-to-PDF Tesseract path still returned `ok=true`.
- PyPDF2 extracted `LocalOCR` and `123` from PaddleOCR PDF outputs for upload,
  async image-to-PDF, merge, and local batch outputs. PyPDF2 shows null
  separators for the CID font encoding, but the text layer is present.

## Runtime Repair

Updated: 2026-06-11

Cause of the PaddleOCR runtime failure:

- `web_app.py`
  - `run_image_pdf_job()` tried to remove `base_pdf_path` even though that
    variable is not defined in the async job function. This made async
    image-to-PDF jobs fail after processing.
  - `run_image_paths_to_pdf()` also used `base_pdf_path` in the Tesseract
    image-path branch without defining it.

- `paddle_ocr_engine.py`
  - PaddleOCR/Paddle predictor calls were not safe under concurrent requests.
    Running PDF OCR and async image-to-PDF at the same time could raise
    `Tensor holds no memory`.

Repair applied:

- Removed the undefined `base_pdf_path` cleanup from `run_image_pdf_job()`.
- Added a local `base_pdf_path` inside `run_image_paths_to_pdf()` for the
  Tesseract image-path branch.
- Added `_PADDLE_PREDICT_LOCK` so PaddleOCR `predict()` / `ocr()` calls are
  serialized inside the web worker.
- Changed `docker-compose.yml` and `run_ocr.bat` local batch mounts to use:
  - `C:/Users/22828/Documents/LocalOCRStudio/input`
  - `C:/Users/22828/Documents/LocalOCRStudio/output`

Reason for data directory move:

- `D:\pdf_ocr_tool\output` entered a Windows device-error state and could not
  be used as a Docker bind mount. The broken directories were preserved as:
  - `D:\pdf_ocr_tool\input.device-error-20260611-212919`
  - `D:\pdf_ocr_tool\output.device-error-20260611-212919`

Runtime repair verification:

- `python -m py_compile web_app.py paddle_ocr_engine.py` passed.
- `GET /api/health` returned `paddleocr.installed=true`.
- `POST /api/image/ocr` with `engine=paddle` recognized `LocalOCR` and `123`.
- `POST /api/image/pdf` with `engine=paddle` generated a searchable PDF.
- `POST /api/image/pdf/job` with `engine=paddle` completed.
- `POST /api/pdf/upload` with `engine=paddle` completed after adding the
  predictor lock.
- `POST /api/merge` with `engine=paddle` completed.
- `POST /api/local/process` with `engine=paddle` completed with the C-drive
  local input/output mount.
- Default `engine=tesseract` image-to-PDF still completed.

## Runtime Repair Follow-up

Updated: 2026-06-11

Additional fixes after source rebuild verification:

- `Dockerfile`
  - Changed gunicorn from a single sync request worker to one worker with four
    threads: `--threads 4`. This keeps `/api/health` and the UI responsive while
    PaddleOCR warms up or handles a long OCR request.

- `docker-compose.yml`
  - Changed the published port to `127.0.0.1:8502:8501` to avoid a Windows
    Docker Desktop IPv6 localhost issue where `localhost` resolved to `::1` and
    the connection hung.
  - Changed the healthcheck URL from `/` to `/api/health`.

- `run_ocr.bat`
  - Changed the browser URL to `http://127.0.0.1:8502`.
  - Changed Docker port publishing to `127.0.0.1:%HOST_PORT%:%CONTAINER_PORT%`.

- `chaoxing_pdf/超星-学习通 PPT 下载器 (独苗纯净版)-7.0.user.js`
  - Changed the default LocalOCR URL and placeholder to `http://127.0.0.1:8502`.
  - Kept the existing `localhost` fallback candidate.

Final verification after rebuilding from source:

- `docker compose up -d --build` succeeded with image `8aae7ab1879c`.
- Container `localocr-studio` is healthy and publishes `127.0.0.1:8502->8501`.
- `curl http://127.0.0.1:8502/api/health` returns `ok=true` and
  `paddleocr.installed=true`.
- PaddleOCR image OCR recognized `LocalOCR` and `123`.
- Health checks remain responsive during PaddleOCR warmup with the threaded
  gunicorn worker.
- PaddleOCR searchable PDFs were generated and text-extracted successfully for:
  - image-to-PDF
  - async image-to-PDF job
  - PDF upload OCR
  - merge OCR
  - local batch OCR
- Default Tesseract image-to-PDF still returns `ok=true`.
- `python -m py_compile web_app.py paddle_ocr_engine.py` passed.
- `node --check static/app.js` passed.
- `node --check` for the Chaoxing userscript passed.

## Web PDF Drop-zone Repair

Updated: 2026-06-11

Issue:

- Dragging a PDF onto the web PDF upload drop-zone could trigger the browser's
  default file-drop navigation and open the PDF directly instead of selecting it
  for OCR.

Repair applied:

- `static/app.js`
  - Added document-level `dragover` and `drop` guards for file drags so dropped
    files cannot navigate the page.
  - Added drop-zone `drop` handling that assigns accepted dropped files to the
    matching `<input type="file">` and dispatches the existing `change` path.
  - Added accept-filter handling for MIME types, wildcard MIME rules, and file
    extensions.
  - Keeps the drag visual state stable by clearing `is-dragging` after drop.

Rollback notes:

- Remove the helper functions `eventHasFiles()`, `preventFileDropNavigation()`,
  `fileMatchesAccept()`, and `assignDroppedFiles()` from `static/app.js`.
- Remove the document-level `dragover` / `drop` listeners from `static/app.js`.
- Restore the previous drop-zone listeners that only toggled `is-dragging`.

Verification:

- `node --check static/app.js` passed.
- `docker compose up -d --build` rebuilt and restarted `localocr-studio`.
- `GET http://127.0.0.1:8502/api/health` returned `ok=true` and
  `paddleocr.installed=true`.
- Chromium drag/drop simulation on `http://127.0.0.1:8502/` confirmed:
  - URL stayed `http://127.0.0.1:8502/`.
  - `#pdf-form input[type=file]` received `drag-test.pdf`.
  - `dragenter`, `dragover`, and `drop` all had `defaultPrevented=true`.
  - The drop-zone kept `has-files=true` and cleared `is-dragging=false`.
