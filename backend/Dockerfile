# Use official lightweight Python image
FROM python:3.11-slim

# Prevent Python from writing .pyc files and buffer stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV BUILD_CACHE_BUSTER=v3_pg_config

# Install system dependencies including Tesseract OCR engine, libpq-dev, postgresql-client, pkg-config, and build headers
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    libgl1 \
    libglib2.0-0 \
    pkg-config \
    default-libmysqlclient-dev \
    libpq-dev \
    postgresql-client \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy clean production requirements file
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy backend source code
COPY . /app/

# Expose default port
EXPOSE 8000

# Run static collection, migrations, and start Gunicorn server
CMD ["sh", "-c", "python manage.py collectstatic --no-input && python manage.py migrate --no-input && gunicorn rag_backend.wsgi:application --bind 0.0.0.0:${PORT:-8000}"]
