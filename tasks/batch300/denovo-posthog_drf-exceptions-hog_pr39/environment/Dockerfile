FROM aweaiteam/denovoswe@sha256:4b0a26e06c03711194d409d3c263fda9a3235f728029d6968003828bb553b7d2
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/drf-exceptions-hog
USER 1000:1000
