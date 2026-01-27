# ContextCommerce Dockerfile
#
# Multi-purpose image for:
# - Django (python manage.py runserver)
# - Worker (python -m contextworker)
#
# For local dev, mount deps as volumes instead of copying.

FROM python:3.13-slim

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"

WORKDIR /app

# Copy pyproject first for layer caching
COPY pyproject.toml uv.lock ./

# For local dev, deps are mounted as volumes
# Create symlinks for uv to find them
RUN mkdir -p /deps

# Copy application code
COPY src/ ./src/
COPY config/ ./config/
COPY harvester/ ./harvester/
COPY manage.py ./

# Install dependencies (will use mounted deps in dev)
# For production, copy deps before this step
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen || uv sync

# Django settings
ENV DJANGO_SETTINGS_MODULE=config.settings
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/src:/deps/contextcore/src:/deps/contextworker/src:/deps/contextrouter/src

# Default command (Django)
CMD ["uv", "run", "python", "manage.py", "runserver", "0.0.0.0:8000"]
