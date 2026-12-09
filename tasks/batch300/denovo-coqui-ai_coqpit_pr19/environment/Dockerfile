FROM aweaiteam/denovoswe@sha256:c87f946596c6aeec46f4c5716ae9f923b73b60e5c8841780f10cdecb0ca6cc84
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/coqpit
USER 1000:1000
