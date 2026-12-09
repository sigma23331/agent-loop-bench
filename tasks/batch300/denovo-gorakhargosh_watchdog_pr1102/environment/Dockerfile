FROM aweaiteam/denovoswe@sha256:8f7a94b2ff771b1fd874e7b16fd51b4a88b9cb224d52668929e2c3d9ac557c01
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/watchdog
USER 1000:1000
