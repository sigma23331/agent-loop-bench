FROM aweaiteam/denovoswe@sha256:425dc760085d51099873b89fd7c969fa8c421765ed6afbbe47afa19d5dc9ba66
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pqdm
USER 1000:1000
