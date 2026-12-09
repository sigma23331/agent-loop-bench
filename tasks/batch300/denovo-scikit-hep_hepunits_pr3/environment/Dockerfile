FROM aweaiteam/denovoswe@sha256:ed391d2c5a59f990400ff394006b2b793b5321705fb1ad713c8e7819dc368a40
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/hepunits
USER 1000:1000
