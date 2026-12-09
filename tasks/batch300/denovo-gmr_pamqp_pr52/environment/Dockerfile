FROM aweaiteam/denovoswe@sha256:130ea0a6c760cb303e1ed3f053fe774d7dcb3590821d8f484a82dda3ad392b48
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pamqp
USER 1000:1000
