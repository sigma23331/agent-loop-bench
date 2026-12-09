FROM aweaiteam/denovoswe@sha256:7255d0a90808c0449603dae21ffb17a40fee8e3a2cdadc2a1b6320fc4d623d83
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/cleo
USER 1000:1000
