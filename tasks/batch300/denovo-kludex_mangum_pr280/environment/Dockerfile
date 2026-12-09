FROM aweaiteam/denovoswe@sha256:29b11de938ed309f4fac2b7ed5461f17a8bd45f69338064099b464137ab59781
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/mangum
USER 1000:1000
