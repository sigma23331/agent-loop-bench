FROM aweaiteam/denovoswe@sha256:aea203f45fc75b0c395905b4fc814cb344294317c471c83ad3e9f8a62495240b
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/fontmath
USER 1000:1000
