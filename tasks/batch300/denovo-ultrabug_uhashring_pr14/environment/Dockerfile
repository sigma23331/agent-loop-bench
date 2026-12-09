FROM aweaiteam/denovoswe@sha256:7b8b28f6cfc5e4b4d7ad11c89ae9b18b4d3e64901ac53cf6c5c972047a0141cd
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/uhashring
USER 1000:1000
