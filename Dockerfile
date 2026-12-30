# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm AS build
WORKDIR /build
# StarDist provides an x86 wheel. On ARM, compile the native extension here.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    rm -f /etc/apt/apt.conf.d/docker-clean \
    && apt-get update && apt-get install -y --no-install-recommends g++ git cmake make
RUN --mount=type=cache,target=/pip-cache \
    python -m pip wheel --cache-dir /pip-cache --timeout 120 --retries 10 --no-deps --wheel-dir /wheels stardist==0.9.2
ARG HIGRA_COMMIT=d078432314391095b204e2a42c784c874e24c3b5
# Higra publishes no Linux ARM64 wheel; compile the same pinned release there.
RUN if [ "$(uname -m)" = aarch64 ]; then \
        python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels \
        "git+https://github.com/higra/Higra.git@${HIGRA_COMMIT}"; \
    else python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels higra==0.6.13; fi
ARG DINOV3_COMMIT=6876159a11b4df116f30f667f8c9888617df0751
RUN python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels \
    "git+https://github.com/facebookresearch/dinov3.git@${DINOV3_COMMIT}" \
    && python -c "import urllib.request; urllib.request.urlretrieve('https://raw.githubusercontent.com/facebookresearch/dinov3/${DINOV3_COMMIT}/LICENSE.md', '/wheels/DINOv3-LICENSE.md')"
ARG BTRACK_COMMIT=a3bd947915efe6837936f9db6db88417f0b51b45
ARG EIGEN_COMMIT=0fd6b4f71dd85b2009ee4d1aeb296e2c11fc9d68
# The published ARM wheel omits libtracker. Compile the release's own library.
RUN git clone --depth 1 --branch v0.7.0 https://github.com/quantumjot/btrack.git /build/btrack \
    && test "$(git -C /build/btrack rev-parse HEAD)" = "$BTRACK_COMMIT" \
    && git clone --depth 1 --branch 3.3.9 https://gitlab.com/libeigen/eigen.git /build/btrack/btrack/include/eigen \
    && test "$(git -C /build/btrack/btrack/include/eigen rev-parse HEAD)" = "$EIGEN_COMMIT" \
    && mkdir -p /build/btrack/btrack/obj /build/btrack/btrack/libs /wheels/btrack-licenses \
    && make -C /build/btrack -j2 CXXFLAGS='-c -std=c++11 -fPIC -I"./btrack/include" -DDEBUG=false -DBUILD_SHARED_LIB' \
    && python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels /build/btrack \
    && cp /build/btrack/LICENSE.md /wheels/btrack-licenses/LICENSE.md \
    && cp /build/btrack/btrack/include/eigen/COPYING* /wheels/btrack-licenses/
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src/ ./src/
RUN python -m pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

FROM eclipse-temurin:21-jre AS java

FROM maven:3.9-eclipse-temurin-21 AS fiji
WORKDIR /build
COPY docker/trackmate-pom.xml pom.xml
RUN mvn -B --no-transfer-progress org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies \
    -DincludeScope=runtime -DoutputDirectory=/opt/Fiji.app/jars \
    && mkdir -p /opt/Fiji.app/provenance \
    && cp pom.xml /opt/Fiji.app/provenance/pom.xml \
    && find /opt/Fiji.app/jars -name '*.jar' -exec sha256sum {} \; > /opt/Fiji.app/provenance/SHA256SUMS

FROM python:3.11-slim-bookworm AS application
ENV CV_CONTAINER=1 CV_PORT=8765 PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1 \
    PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 HOME=/models \
    CELLPOSE_LOCAL_MODELS_PATH=/models/cellpose KERAS_HOME=/models/keras \
    MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib NUMBA_CACHE_DIR=/tmp/numba \
    TF_CPP_MIN_LOG_LEVEL=2 TF_NUM_INTEROP_THREADS=1 TF_NUM_INTRAOP_THREADS=2 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 FIJI_APP=/opt/Fiji.app \
    JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
WORKDIR /opt/cv
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libgomp1 libglib2.0-0 libgl1 libcurl4 openssh-client \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir /workspace /data /models && chmod 1777 /models
RUN --mount=type=cache,target=/pip-cache \
    PIP_NO_CACHE_DIR=false python -m pip install --cache-dir /pip-cache --timeout 120 --retries 10 --index-url https://download.pytorch.org/whl/cpu \
    torch==2.10.0+cpu torchvision==0.25.0+cpu
COPY docker/requirements.txt .
COPY --from=build /wheels/higra-*.whl /tmp/
RUN python -m pip install --no-deps /tmp/higra-*.whl && rm /tmp/higra-*.whl
RUN --mount=type=cache,target=/pip-cache \
    PIP_NO_CACHE_DIR=false python -m pip install --cache-dir /pip-cache --timeout 120 --retries 10 -r requirements.txt
COPY --from=build /wheels/dinov3-*.whl /tmp/
COPY --from=build /wheels/DINOv3-LICENSE.md /usr/share/licenses/dinov3/LICENSE.md
RUN python -m pip install --no-deps /tmp/dinov3-*.whl && rm /tmp/dinov3-*.whl
COPY --from=build /wheels/stardist-*.whl /tmp/
RUN python -m pip install /tmp/stardist-*.whl && rm /tmp/stardist-*.whl
COPY --from=build /wheels/btrack-*.whl /tmp/
COPY --from=build /wheels/btrack-licenses /usr/share/licenses/btrack/native
RUN python -m pip install --force-reinstall --no-deps /tmp/btrack-*.whl && rm /tmp/btrack-*.whl
COPY --from=build /wheels/cytotoxicvision-*.whl /tmp/
RUN python -m pip install /tmp/cytotoxicvision-*.whl && rm /tmp/cytotoxicvision-*.whl \
    && python -m pip check
COPY --from=java /opt/java/openjdk /opt/java/openjdk
COPY --from=fiji /opt/Fiji.app /opt/Fiji.app
RUN apt-get update && apt-get install -y --no-install-recommends libegl1 libegl-mesa0 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*
COPY docker/visualization-requirements.txt ./
RUN --mount=type=cache,target=/pip-cache \
    PIP_NO_CACHE_DIR=false python -m pip install --cache-dir /pip-cache --timeout 120 --retries 10 -r visualization-requirements.txt \
    && python -m pip check
ENV PYVISTA_OFF_SCREEN=true VTK_DEFAULT_OPENGL_WINDOW=vtkEGLRenderWindow LIBGL_ALWAYS_SOFTWARE=1
COPY docker/entrypoint.py docker/check.py docker/check_workers.py docker/check_scene.py ./
RUN --network=none HOME=/tmp KERAS_HOME=/tmp/keras python -I check.py
RUN --network=none HOME=/tmp KERAS_HOME=/tmp/keras python -I check_workers.py
RUN --network=none HOME=/tmp python -I check_scene.py
EXPOSE 8765
HEALTHCHECK --interval=10s --timeout=4s --start-period=30s --retries=6 \
    CMD python -I -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['CV_PORT']+'/healthz',timeout=3).close()"
ENTRYPOINT ["python", "-I", "/opt/cv/entrypoint.py"]
