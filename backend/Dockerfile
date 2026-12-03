FROM python:3.12-slim

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
# Tesseract OCR with Marathi, Hindi and English (Phase 5, D-077). LibreOffice is optional (D-079).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-mar tesseract-ocr-hin \
    && rm -rf /var/lib/apt/lists/*
# Chromium renders PDFs with correct Marathi/Hindi shaping (receipts now, exports in Phase 4).
RUN pip install -r requirements-dev.txt \
    && python -m playwright install --with-deps chromium

COPY . .

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
