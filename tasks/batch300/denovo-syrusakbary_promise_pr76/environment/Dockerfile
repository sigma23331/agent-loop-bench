FROM aweaiteam/denovoswe@sha256:b723e01784cb1c4627ebc99b3cf865d268ab64826042c957e08b94d27ab14c76
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/promise
USER 1000:1000
