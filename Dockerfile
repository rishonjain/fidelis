# API, worker and MCP server share this image.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Tesseract reads scanned statements (parsers/pdf.py: ocr). Cleaning the apt lists keeps the image small.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api api
COPY parsers parsers
COPY pipeline pipeline
COPY mcp_server mcp_server
COPY evals evals
RUN useradd --create-home app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000
# PORT is set by hosts such as Render; 8000 otherwise.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
