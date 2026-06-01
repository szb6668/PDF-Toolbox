# LocalOCR Studio

<p align="center">
  <strong>A low-cost, local-first OCR workspace for searchable PDFs and everyday document processing.</strong>
</p>

<p align="center">
  <a href="README.md">English</a> |
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-0d806b">
  <img alt="Docker" src="https://img.shields.io/badge/deploy-Docker-2496ED?logo=docker&logoColor=white">
  <img alt="OCR languages" src="https://img.shields.io/badge/OCR-中文%20%2B%20English-0d806b">
  <img alt="Local first" src="https://img.shields.io/badge/privacy-local--first-162123">
</p>

LocalOCR Studio turns a personal computer into a private document OCR workstation. It adds searchable text layers to scanned PDFs, extracts text from images, converts images into PDFs, and merges documents through a clean browser interface.

The default Docker image includes OCRmyPDF, Tesseract, Simplified Chinese (`chi_sim`) and English (`eng`). No cloud server, paid API, or third-party document upload is required.

## Why LocalOCR Studio?

| Benefit | What it means |
| --- | --- |
| Low-cost local deployment | Run on an existing Windows PC with Docker Desktop. No rented server or subscription is required. |
| Private by default | Documents are processed on your own machine instead of being uploaded to a third-party OCR service. |
| Practical OCR modes | Skip existing text layers, redo OCR, or force OCR for difficult scanned documents. |
| Chinese + English recognition | The bundled Tesseract language packs support Simplified Chinese, English, and mixed-language documents. |
| Large-file workflow | Put large PDFs into `input/`, process them from the browser, and collect results from `output/`. |

## Features

- Add searchable OCR text layers to one or more PDFs
- Process browser uploads or a local batch queue
- Extract text from PNG, JPG, JPEG, and WEBP images
- Combine images into a PDF, with optional OCR
- Merge multiple PDFs into one document
- Attempt PPT/PPTX conversion through PowerPoint COM when running locally on Windows
- Access the local service from your own devices through Tailscale

## Quick Start

### Windows: One Click

1. Install and start [Docker Desktop](https://www.docker.com/products/docker-desktop/).
2. Double-click `run_ocr.bat`.
3. Open [http://localhost:8502](http://localhost:8502).

The launcher builds the image, creates `input/` and `output/`, starts the container, and opens the browser.

### Docker Compose

```bash
docker compose up --build -d
```

Then open [http://localhost:8502](http://localhost:8502).

### Docker Run

```bash
docker build -t localocr-studio .
docker run --rm -p 8502:8501 \
  -v "$(pwd)/input:/app/input" \
  -v "$(pwd)/output:/app/output" \
  localocr-studio
```

## OCR Modes

| Mode | Best for |
| --- | --- |
| Skip existing text | Recommended default. Keeps existing text layers and OCRs scanned pages. |
| Redo OCR | Replaces inaccurate or broken text layers. |
| Force OCR | Rasterizes and recognizes every page. Slower, but useful for difficult files. |

Compression levels trade processing time for file size. Start with level `1` for everyday use.

## Recognition Scope

The bundled image recognizes:

- Simplified Chinese: `chi_sim`
- English: `eng`
- Mixed Chinese and English documents: `chi_sim+eng`

Recognition quality depends on scan resolution, contrast, page rotation, font style, and source image quality. LocalOCR Studio uses OCRmyPDF and Tesseract rather than a hosted AI API, keeping deployment inexpensive and documents local.

## Large PDFs

For large files, avoid browser uploads:

1. Put PDFs into `input/`.
2. Open the **Local Batch** tab.
3. Start processing.
4. Collect searchable PDFs from `output/`.

Both folders are mounted into the container and ignored by Git.

## Remote Access

LocalOCR Studio can remain on your home or office computer while your other devices access it through the same Tailscale network. See [TAILSCALE_SETUP.md](TAILSCALE_SETUP.md).

## Project Layout

```text
.
├── web_app.py                       # Flask backend and API
├── templates/index.html             # Browser UI
├── static/                          # Styles, interactions, vendored GSAP
├── Dockerfile                       # OCR runtime image
├── docker-compose.yml               # Low-cost local deployment
├── requirements.txt                 # Web app Python dependencies
├── run_ocr.bat                      # Windows one-click launcher
├── TAILSCALE_SETUP.md               # Private remote access guide
├── app.py                           # Earlier Streamlit version, kept for reference
├── images_and_docs_to_pdf.py        # Earlier Windows desktop version
└── requirements.desktop-legacy.txt  # Legacy desktop dependencies
```

## Tech Stack

- Flask and Gunicorn
- OCRmyPDF
- Tesseract OCR
- Pillow, pytesseract, and PyPDF2
- Docker

## Legacy Desktop Version

The earlier `images_and_docs_to_pdf.py` desktop utility remains available for compatibility. Install `requirements.desktop-legacy.txt`, Tesseract OCR, and Microsoft PowerPoint before using it on Windows.

## Limitations

- Browser uploads are limited to `500 MB` per request.
- The Docker container runs on Linux and cannot call Windows PowerPoint COM. PDF merging works normally; PPT/PPTX files are skipped in the container.
- This project currently bundles Simplified Chinese and English. Add more Tesseract language packs in the Docker image if needed.

## License

[MIT](LICENSE)
