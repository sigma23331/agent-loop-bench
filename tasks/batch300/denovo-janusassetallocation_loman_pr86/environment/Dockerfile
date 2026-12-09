FROM aweaiteam/denovoswe@sha256:e5da7f28c2313969453b95397ba6c3ca88003ebeccacce7eaac8ad52a0c8a25b
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/loman
USER 1000:1000
