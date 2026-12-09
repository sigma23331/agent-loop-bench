FROM aweaiteam/denovoswe@sha256:d8ba803e58e40e96f4568bcf1447cb60ceee8ea7ca7bee766cc04587a22a3a43
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/wn
USER 1000:1000
