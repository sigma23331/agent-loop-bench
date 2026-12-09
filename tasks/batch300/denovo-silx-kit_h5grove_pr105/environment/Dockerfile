FROM aweaiteam/denovoswe@sha256:60f3111216d28c944e2d606912085887c5a9811c0560068f7d1630ce92b5e3e3
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/h5grove
USER 1000:1000
