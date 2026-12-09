FROM aweaiteam/denovoswe@sha256:7bb78a42ca7fcafece3139ae4fc15049ca12d6d2f87df5284e1cb210dbf6a034
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/formulae
USER 1000:1000
