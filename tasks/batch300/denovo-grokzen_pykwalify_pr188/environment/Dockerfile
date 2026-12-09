FROM aweaiteam/denovoswe@sha256:b3f076a72b9ec41795ac8adc59692ecdbecbb6f6e8816462e442c4c4543ca077
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pykwalify
USER 1000:1000
