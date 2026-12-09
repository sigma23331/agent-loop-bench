FROM aweaiteam/denovoswe@sha256:b82854bbd28dc1260dba55c0c3c6a534935741889e73c62600bc03b35cf58d60
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/premailer
USER 1000:1000
