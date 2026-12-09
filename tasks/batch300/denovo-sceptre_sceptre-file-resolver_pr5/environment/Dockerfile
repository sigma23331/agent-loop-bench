FROM aweaiteam/denovoswe@sha256:f5e82aaaae2cd97b9128bac8dea771acec9a1e4ac9177ceaf3d54b386d0a7ac3
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/sceptre-file-resolver
USER 1000:1000
