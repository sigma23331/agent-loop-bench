FROM aweaiteam/denovoswe@sha256:404421cc70c441edf578e88fe4f32857f48d3a256ca3ee886766a37db9439f3c
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/geomet
USER 1000:1000
