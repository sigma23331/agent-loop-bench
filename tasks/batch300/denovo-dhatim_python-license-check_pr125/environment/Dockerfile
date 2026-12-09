FROM aweaiteam/denovoswe@sha256:924423fb9923713609b56d223e00fcd6b6fd9cd9435005a3c3a0863104b7c5e0
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/python-license-check
USER 1000:1000
