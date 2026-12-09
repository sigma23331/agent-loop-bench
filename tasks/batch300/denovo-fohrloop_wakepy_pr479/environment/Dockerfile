FROM aweaiteam/denovoswe@sha256:7e96fab16bfe0eb325d39358035f4684b5c680a15b9306b396f914bb280e43e2
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/wakepy
USER 1000:1000
