# =============================================================================
# Multi-stage Dockerfile for the Flask API
# =============================================================================
#
# Stage 1 (builder): installs deps into a clean venv
# Stage 2 (runtime): copies only the venv + source — no build tools in prod
#
# Multi-stage builds reduce image size and attack surface.
# =============================================================================

# ---- Stage 1: Builder -------------------------------------------------------
FROM python:3.11-slim AS builder

WORKDIR /build

# Install only what's needed to compile Python packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    ncurses-bin \
    libncurses6 \
    && rm -rf /var/lib/apt/lists/*

# Create a virtual environment to isolate dependencies
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt


# ---- Stage 2: Runtime -------------------------------------------------------
FROM python:3.11-slim AS runtime

# Security: run as non-root user
RUN groupadd --gid 1001 appgroup && \
    useradd --uid 1001 --gid appgroup --shell /bin/bash --create-home appuser

# Patch CVE-2025-69720: buffer overflow in ncurses (progs/infocmp.c).
# The builder-stage ncurses install is discarded; this upgrades the copies
# that ship inside python:3.11-slim, which is what ECR actually scans.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libncurses6 \
    libncursesw6 \
    ncurses-bin \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy the pre-built venv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy application source
COPY src/ ./src/

# Build-time metadata (passed in by CodeBuild buildspec-build.yml)
ARG APP_VERSION=unknown
ARG BUILD_DATE=unknown
ARG GIT_COMMIT=unknown

ENV APP_VERSION=${APP_VERSION} \
    FLASK_ENV=production \
    APP_PORT=5000

# Labels follow OCI image spec — useful for auditing in ECR
LABEL org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${GIT_COMMIT}" \
      org.opencontainers.image.title="aws-cicd-demo-flask-api"

# Expose the app port (informational; ECS security groups control actual access)
EXPOSE 5000

# Switch to non-root user
USER appuser

# Healthcheck: mirrors the ALB health check configuration in Terraform
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/health')" \
    || exit 1

# Use gunicorn for production (instead of the Flask dev server)
# --workers: typically 2 * CPU_COUNT + 1; 2 works for 0.25 vCPU Fargate
CMD ["gunicorn", \
     "--bind", "0.0.0.0:5000", \
     "--workers", "1", \
     "--threads", "4", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "src.app:app"]
