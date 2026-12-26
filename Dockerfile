# syntax=docker/dockerfile:1.7
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Create non-root user and writable directories upfront
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data /app/backups \
    && chown -R appuser:appuser /app

<<<<<<< HEAD
# 1. Download dependencies first
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip download -d /tmp/wheels -r requirements.txt

# 2. Install downloaded dependencies
RUN pip install --no-index --find-links=/tmp/wheels -r requirements.txt \
    && rm -rf /tmp/wheels

# 3. Copy application (tests and unwanted files excluded via .dockerignore)
=======
# Install dependencies and remove what the app never imports, in ONE layer.
# Files deleted in a later layer still take up space in the image, so every
# download, install and cleanup step must share this single RUN.
#  - tests/ and test/ folders shipped inside packages (about 65 MB)
#  - type stubs (*.pyi), Cython sources (*.pxd) and C headers (*.h), build-time only
# The import check at the end fails the build if a cleanup ever removes something the app needs.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && SP="$(python -c 'import sysconfig;print(sysconfig.get_paths()["purelib"])')" \
    && find "$SP" -depth \( -type d \( -name tests -o -name test \) -o -name '*.pyi' -o -name '*.pxd' \) -exec rm -rf {} + \
    && find "$SP" -name '*.h' -delete \
    && rm -rf /root/.cache \
    && python -c "import streamlit, pandas, pyarrow, plotly, numpy, sqlalchemy, psycopg, msal, google.auth, \
google_auth_oauthlib, webauthn, cryptography, PIL, bcrypt, jwt, httpx, requests, alembic, itsdangerous, dotenv, altair, pydeck; print('dependency check ok')"

# Copy application (tests and unwanted files excluded via .dockerignore)
>>>>>>> 775e5bb (Release 2.7.0: layout, branding, theme overlays, Docker size)
COPY --chown=appuser:appuser . .

USER appuser
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"

CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
