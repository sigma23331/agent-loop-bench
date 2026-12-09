FROM aweaiteam/denovoswe@sha256:ece0dceb483f28a27a39c17dcbc1408ab7a0aa0a74bb631abf6f6b5573a6808c
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/python-metar-taf-parser
USER 1000:1000
