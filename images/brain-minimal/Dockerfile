# syntax=docker/dockerfile:1
# FTBench brain-minimal: Python 3.12, NumPy and brain-comm, no GPU framework.
#
# Serves small CPU policies (examples/zero_policy, scripted baselines) and is the policy side of FTBench's
# integration tests. GPU policies (PyTorch, JAX) use a brain image built for their framework.
#
#   docker build -t ftbench/brain-minimal:dev images/brain-minimal
#
# The base image and brain-comm are pinned. Only the wire protocol must equal the sandbox's
# (ai.unidroid.brain-comm.protocol); BRAIN_COMM_COMMIT is a later commit of protocol 1.0 that also refuses hidden
# files and symlinks under weights/.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ARG BRAIN_COMM_COMMIT=b08ec48324b5d9e8de86c1ccca62b7b38d0e9d8b
ARG BRAIN_COMM_PROTOCOL=1.0
LABEL org.opencontainers.image.title="ftbench-brain-minimal" \
      org.opencontainers.image.source="https://github.com/Unidroid-AI/FTBench" \
      org.opencontainers.image.licenses="BSD-3-Clause" \
      ai.unidroid.brain-comm.commit="${BRAIN_COMM_COMMIT}" \
      ai.unidroid.brain-comm.protocol="${BRAIN_COMM_PROTOCOL}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install --no-cache-dir "numpy==2.2.6" "msgpack==1.1.1" \
        "brain-comm @ https://github.com/Unidroid-AI/brain-comm/archive/${BRAIN_COMM_COMMIT}.tar.gz" \
    && test "$(brain-comm version)" = "${BRAIN_COMM_PROTOCOL}"

CMD ["brain-comm", "serve", "--replicas", "1", "--submission", "/submission"]
