FROM aweaiteam/denovoswe@sha256:b25ffb1e2685730b3af2127097a77bf150d65c04b832b11d58d67baecbd73704
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/contentful-management.py
USER 1000:1000
