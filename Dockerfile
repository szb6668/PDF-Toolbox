FROM python:3.10-slim

# Use Aliyun Debian mirrors for faster builds in China.
RUN sed -i 's/deb.debian.org/mirrors.aliyun.com/g' /etc/apt/sources.list.d/debian.sources

# Install OCR system dependencies.
RUN apt-get update && apt-get install -y \
    ocrmypdf \
    tesseract-ocr \
    tesseract-ocr-chi-sim \
    tesseract-ocr-eng \
    ghostscript \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/

COPY web_app.py .
COPY templates ./templates
COPY static ./static

RUN mkdir -p /app/input /app/output

EXPOSE 8501
VOLUME ["/app/input", "/app/output"]

CMD ["gunicorn", "-w", "1", "-b", "0.0.0.0:8501", "--timeout", "3600", "web_app:app"]
