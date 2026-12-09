FROM aweaiteam/denovoswe@sha256:40bc59ab423fc6977e7b6db1f60d9289074dcfdbc64019e3d4953687a8195fd0
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pytermgui
USER 1000:1000
