FROM aweaiteam/denovoswe@sha256:355bf0ff732623547de465f0f5e0c964f471bfdbf721458ca8954498b9030860
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pytest-httpbin
USER 1000:1000
