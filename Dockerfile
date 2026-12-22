# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm AS build
WORKDIR /build
# StarDist provides an x86 wheel. On ARM, compile the native extension here.
RUN apt-get update && apt-get install -y --no-install-recommends g++ \
    && python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels stardist==0.9.2
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src/ ./src/
RUN python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

FROM python:3.11-slim-bookworm
ENV CV_CONTAINER=1 CV_PORT=8765 PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1 \
    PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 HOME=/models \
    CELLPOSE_LOCAL_MODELS_PATH=/models/cellpose KERAS_HOME=/models/keras \
    MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib NUMBA_CACHE_DIR=/tmp/numba \
    TF_CPP_MIN_LOG_LEVEL=2 TF_NUM_INTEROP_THREADS=1 TF_NUM_INTRAOP_THREADS=2 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
WORKDIR /opt/cv
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libgomp1 libglib2.0-0 libgl1 libcurl4 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir /workspace /data /models && chmod 1777 /models
RUN python -m pip install --index-url https://download.pytorch.org/whl/cpu \
    torch==2.10.0+cpu torchvision==0.25.0+cpu
COPY docker/requirements.txt .
RUN python -m pip install -r requirements.txt
COPY --from=build /wheels/stardist-*.whl /tmp/
RUN python -m pip install /tmp/stardist-*.whl && rm /tmp/stardist-*.whl
COPY --from=build /wheels/cytotoxicvision-*.whl /tmp/
RUN python -m pip install /tmp/cytotoxicvision-*.whl && rm /tmp/cytotoxicvision-*.whl \
    && python -m pip check
COPY docker/entrypoint.py docker/check.py ./
RUN --network=none HOME=/tmp KERAS_HOME=/tmp/keras python -I check.py
EXPOSE 8765
HEALTHCHECK --interval=10s --timeout=4s --start-period=30s --retries=6 \
    CMD python -I -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['CV_PORT']+'/healthz',timeout=3).close()"
ENTRYPOINT ["python", "-I", "/opt/cv/entrypoint.py"]
