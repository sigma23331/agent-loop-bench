FROM aweaiteam/denovoswe@sha256:572842799db26d3b0900d52b4a605d38c8315dbc866098cdcdaf24008da48ad7
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/rasa-sdk
USER 1000:1000
