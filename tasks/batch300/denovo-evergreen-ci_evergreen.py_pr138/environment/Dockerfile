FROM aweaiteam/denovoswe@sha256:b39d206dbce74bdec81454a20b3f13d3eb31fec2e8b7a1787c8cf971085440dd
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/evergreen.py
USER 1000:1000
