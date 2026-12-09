FROM aweaiteam/denovoswe@sha256:85933b8d2b6c8ee9f72870e0bd2a60ce91a3f7b243b8803d3880ebdffd053a4a
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/blockbuster
USER 1000:1000
