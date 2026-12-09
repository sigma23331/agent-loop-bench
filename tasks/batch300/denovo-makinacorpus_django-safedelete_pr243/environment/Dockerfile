FROM aweaiteam/denovoswe@sha256:9cf0079a23aa5b426545a226af2be5224d35bb2f0b4b2b26fe48cf4ff4cacc83
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/django-safedelete
USER 1000:1000
