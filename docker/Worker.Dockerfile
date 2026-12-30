# syntax=docker/dockerfile:1
ARG CV_BASE_IMAGE=cytotoxicvision:3.0.0
FROM ${CV_BASE_IMAGE} AS cpu
HEALTHCHECK NONE
WORKDIR /workspace
ENTRYPOINT ["python", "-m", "cytotoxicvision.worker"]
CMD ["--help"]

FROM cpu AS cuda
RUN python -m pip install --upgrade --index-url https://download.pytorch.org/whl/cu128 \
    torch==2.10.0+cu128 torchvision==0.25.0+cu128 \
    && python -m pip check \
    && python -c "import torch; assert torch.version.cuda == '12.8'"
