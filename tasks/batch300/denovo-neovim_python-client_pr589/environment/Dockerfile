FROM aweaiteam/denovoswe@sha256:6c9bc9bef12389bbfbe67eb3970652fd740138481a33e59f45c2a36a6bc54475
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/python-client
USER 1000:1000
