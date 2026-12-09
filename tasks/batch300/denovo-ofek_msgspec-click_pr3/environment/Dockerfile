FROM aweaiteam/denovoswe@sha256:654a13145e6dd0fa31e9fb61b42fa1aa5cdb41cb40a2cce68923547c6b217518
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/msgspec-click
USER 1000:1000
