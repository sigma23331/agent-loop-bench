FROM aweaiteam/denovoswe@sha256:890b9414d509f0d92cc628d060bdbfefa22ad7532e12db773fa11e6670bd2d72
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/jinjanator-plugins
USER 1000:1000
