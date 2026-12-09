FROM aweaiteam/denovoswe@sha256:862e0a2f1e87ba8e7a755e9fc3d63662a41ab265dfb2cb1382398e9000284b19
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/compact-json
USER 1000:1000
