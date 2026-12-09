FROM aweaiteam/denovoswe@sha256:711657aedae7a3482b3f31ef3d5bd3311193e4c4a68a851ce4277c4bd0a59ad1
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/yourdfpy
USER 1000:1000
