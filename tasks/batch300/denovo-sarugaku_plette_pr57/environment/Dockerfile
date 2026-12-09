FROM aweaiteam/denovoswe@sha256:15a92081f282c9dbcca12ac197f577c1bfed168c4734c8a3a67f0d52e29a9b70
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/plette
USER 1000:1000
