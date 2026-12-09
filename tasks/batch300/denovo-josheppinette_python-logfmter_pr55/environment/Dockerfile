FROM aweaiteam/denovoswe@sha256:66221f5821a77ee198f80b07b0302833c8122d0d52b4f9fcd9d01b4416655e4b
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/python-logfmter
USER 1000:1000
