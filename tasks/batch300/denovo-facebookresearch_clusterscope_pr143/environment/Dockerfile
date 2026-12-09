FROM aweaiteam/denovoswe@sha256:38d5a5d3f18bff5270b6efc9ddb64f80f81fe43172e56aa24e64146764bcd543
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/clusterscope
USER 1000:1000
