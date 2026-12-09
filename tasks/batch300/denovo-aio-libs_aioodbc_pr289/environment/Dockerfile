FROM aweaiteam/denovoswe@sha256:7054492f98ef2c8c5525d730c014356fad14d5fec01b241e52a4b7e4b3c826e0
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/aioodbc
USER 1000:1000
