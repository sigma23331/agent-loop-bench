FROM aweaiteam/denovoswe@sha256:7b1553dae47afac53bd520379dda502a0eeda190e5ae94ec953ddbc991bfa194
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/cutlet
USER 1000:1000
