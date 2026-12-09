FROM aweaiteam/denovoswe@sha256:7d23e860caf9707d6da24dd01aa4e4fc8b39d5590f88f3daa9e416a0288878b0
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/codetiming
USER 1000:1000
