FROM aweaiteam/denovoswe@sha256:aeed5031fcd10e205cd5b587d0d6d8c691f4007e024cf84d4b82fbace2f4fce1
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/vininfo
USER 1000:1000
