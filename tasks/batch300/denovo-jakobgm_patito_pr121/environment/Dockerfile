FROM aweaiteam/denovoswe@sha256:d4afc9e590df16957d099c096a3b3f49718dc7962f672cc507bee7e24d66a8cb
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/patito
USER 1000:1000
