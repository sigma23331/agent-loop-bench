FROM aweaiteam/denovoswe@sha256:7a6930482fdee4ca66064ae88f41650a4b58062ee52140da8f49b280ef9b9513
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/copybook
USER 1000:1000
