FROM --platform=linux/amd64 ghcr.io/laude-institute/t-bench/ubuntu-24-04:20250624@sha256:9ae5033b4f62fbffd63896353f2c8e02939764fac81311608e4e731f0b4a8db5
USER root
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv git gcc g++ make cmake libc6-dev zlib1g-dev libgtest-dev gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf qemu-system-misc \
    && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/pytest-proj/.venv \
    && /opt/pytest-proj/.venv/bin/python -m pip install --no-cache-dir pytest==8.4.1
COPY starter.tar.gz /tmp/source.tar.gz
RUN rm -rf /app /tests /solution && mkdir -p /app/lock /tmp/agent-home \
    && tar -xzf /tmp/source.tar.gz -C /app/lock && rm -f /tmp/source.tar.gz \
    && chown -R 1000:1000 /app /tmp/agent-home
COPY --chown=1000:1000 INSTRUCTION.md /app/INSTRUCTION.md
ENV PATH="/opt/pytest-proj/.venv/bin:$PATH" HOME="/tmp/agent-home" PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
USER 1000:1000
