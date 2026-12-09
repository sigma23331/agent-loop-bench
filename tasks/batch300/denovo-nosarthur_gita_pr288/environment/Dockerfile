FROM aweaiteam/denovoswe@sha256:921d97544fe7ccfc5bf238222f4c4823275be2d073ffe17a36da2316bd9d417a
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/gita
USER 1000:1000
