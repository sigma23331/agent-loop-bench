FROM aweaiteam/denovoswe@sha256:2df1f9472d8521552bc063b5ff25cab4d5a012f1f06a6291da9955f7cb1e58aa
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/tokenize-rt
USER 1000:1000
