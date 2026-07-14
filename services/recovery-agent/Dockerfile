FROM python:3.12.13-alpine3.23@sha256:601d3d3797e90e2534782e69c85fafb7971b43f24c7b1b079b7e48dd435e458d AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

WORKDIR /app

COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir --requirement requirements.lock

COPY app ./app

# Root is retained only because Docker Desktop exposes its socket to root in this
# local boundary. The container remains non-privileged, capability-free,
# read-only, internal-only, and limited to fixed booking-service operations.
USER root
EXPOSE 8200

FROM base AS test

COPY requirements-test.txt requirements-test.lock ./
RUN pip install --no-cache-dir --requirement requirements-test.lock
COPY pytest.ini ./
COPY tests ./tests

FROM base AS runtime

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8200", "--no-access-log"]
