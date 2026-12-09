FROM aweaiteam/denovoswe@sha256:ab5c6d987f18df7f4508f4e87f00c65995d2897d9991cfc197664e4e95cdb495
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pre-commit-hooks
USER 1000:1000
