FROM aweaiteam/denovoswe@sha256:5f3d958cf2d677a0e7c862de13eefccb9cff205bd066e7ed499108dbd5fc4b77
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/click-loglevel
USER 1000:1000
