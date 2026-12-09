FROM aweaiteam/denovoswe@sha256:94ca37266d7c1c3188d82941dccbbd1d84260245b6bc7bd20715991cec10a2ee
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pykdebugparser
USER 1000:1000
