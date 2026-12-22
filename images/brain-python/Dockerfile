# syntax=docker/dockerfile:1
# FTBench brain-python: a generic image that serves a custom Python policy with brain-comm.
#
#   docker build --target slim  -t ftbench/brain-python:slim  images/brain-python   # numpy only, ~250 MB
#   docker build --target torch -t ftbench/brain-python:torch images/brain-python   # + PyTorch (CUDA 12.8), ~11 GB
#
# The policy folder is mounted read-only at /submission; anything else the policy needs must be installed here
# (the leaderboard runs policies with no network). brain-comm is pinned to the same release as Unidroid's brain
# images, and the protocol label is checked against the sandbox's by `ftbench run` and `ftbench policy check`.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ${PYTHON_IMAGE} AS builder
ARG BRAIN_COMM_COMMIT=4cb6ad66b4381d3ba461e6481a2a50d63e45f8d0
ADD https://github.com/Unidroid-AI/brain-comm.git#${BRAIN_COMM_COMMIT} /tmp/comm
RUN pip wheel --no-deps --wheel-dir /wheels /tmp/comm


FROM ${PYTHON_IMAGE} AS slim
ARG BRAIN_COMM_COMMIT=4cb6ad66b4381d3ba461e6481a2a50d63e45f8d0
ARG BRAIN_COMM_PROTOCOL=1.0
LABEL ai.unidroid.brain-comm.commit="${BRAIN_COMM_COMMIT}" \
      ai.unidroid.brain-comm.protocol="${BRAIN_COMM_PROTOCOL}" \
      org.opencontainers.image.source="https://github.com/Unidroid-AI/FTBench" \
      org.opencontainers.image.description="Generic brain-comm image for custom Python policies" \
      org.opencontainers.image.licenses="BSD-3-Clause"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
# Wire libraries for the remote-server templates (OpenPI websocket, GR00T ZeroMQ) are small, so always present.
RUN --mount=type=bind,from=builder,source=/wheels,target=/wheels \
    pip install numpy==2.2.6 msgpack==1.1.0 msgpack-numpy==0.4.8 websockets==15.0.1 pyzmq==27.0.1 \
    && pip install --no-deps --no-index /wheels/*.whl \
    && test "$(python -c 'import brain_comm; print(brain_comm.PROTOCOL_VERSION)')" = "${BRAIN_COMM_PROTOCOL}"
WORKDIR /submission
CMD ["brain-comm", "serve", "--replicas", "1"]


FROM slim AS torch
ENV TORCHINDUCTOR_CACHE_DIR=/cache/inductor \
    TRITON_CACHE_DIR=/cache/triton
# The torch wheel ships its own CUDA libraries; the host only needs an NVIDIA driver and the container toolkit.
RUN pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu128 \
    && python -c "import torch; print(torch.__version__)"
