FROM aweaiteam/denovoswe@sha256:36e18ce054c19027ba8c6ab497fbed58727fa1302d0c1418d5824c944a199a8c
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/adaptix
USER 1000:1000
