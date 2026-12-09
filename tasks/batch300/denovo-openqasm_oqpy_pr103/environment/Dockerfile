FROM aweaiteam/denovoswe@sha256:6a071e188bbba40572e09e002725ba45b2d61573b4b345a65b384411b7ae7d00
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/oqpy
USER 1000:1000
