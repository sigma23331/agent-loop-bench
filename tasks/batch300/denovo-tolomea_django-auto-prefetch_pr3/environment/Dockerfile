FROM aweaiteam/denovoswe@sha256:d7f3c19d469468f5868f099d81a16e252a871a258395b5b2f688f9b0ad73bec2
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/django-auto-prefetch
USER 1000:1000
