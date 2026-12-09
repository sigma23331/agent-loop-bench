FROM aweaiteam/denovoswe@sha256:45cbcd2d4c54ce8f4a9b08b767dd802f1b08029dc5391cbc4abdfc2e80946a50
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/salt-lint
USER 1000:1000
