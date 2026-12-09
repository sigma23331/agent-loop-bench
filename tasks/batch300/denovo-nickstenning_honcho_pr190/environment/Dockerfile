FROM aweaiteam/denovoswe@sha256:d7ea1cbaaac8719dfd79512394751302383dba46cd5ba4e12e5bc4cd7d47a38c
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/honcho
USER 1000:1000
