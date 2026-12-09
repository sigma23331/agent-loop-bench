FROM aweaiteam/denovoswe@sha256:32dc3eb39e8c10fb428eed9b9c683dd9fa571263431b55bf5a8b11ad18878228
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/datacompy
USER 1000:1000
