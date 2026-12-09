FROM aweaiteam/denovoswe@sha256:7c231f55cca646344c337baccae2f498d8d9af82e8e9ffe2a7b97eec8b5b1de4
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/beniget
USER 1000:1000
