FROM aweaiteam/denovoswe@sha256:1b221a83b3acf9665e4f96231666c57503ff2bcefd1a512756d07a3c6e34ce74
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/lollipop
USER 1000:1000
