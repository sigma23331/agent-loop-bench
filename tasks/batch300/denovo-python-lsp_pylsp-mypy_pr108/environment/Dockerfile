FROM aweaiteam/denovoswe@sha256:1554a3f66cd15005dc7b8c0c46d47b1f28ed24c637a8054737e6eabec0ce6d1d
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pylsp-mypy
USER 1000:1000
