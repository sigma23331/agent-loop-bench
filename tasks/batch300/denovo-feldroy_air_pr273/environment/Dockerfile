FROM aweaiteam/denovoswe@sha256:f57788cf758557dc3e14d872ce72c3d125edf28de3f39472315ed891725ab0bc
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/air
USER 1000:1000
