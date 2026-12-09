FROM aweaiteam/denovoswe@sha256:f5df68d6fa9d7c5a42995f073945027394fe9b1cce5f11f73fc7938021eda54d
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/binary
USER 1000:1000
