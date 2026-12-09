FROM aweaiteam/denovoswe@sha256:dd14ae538055d777299c99a152ce0114d824682773352b664c4eaf73d75336de
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pyconify
USER 1000:1000
