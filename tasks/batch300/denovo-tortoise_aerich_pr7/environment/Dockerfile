FROM aweaiteam/denovoswe@sha256:459ca0a95463d1f32825b51f1b3ff0bb582b7e3060da1e33ae5ac562954e74ae
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/aerich
USER 1000:1000
