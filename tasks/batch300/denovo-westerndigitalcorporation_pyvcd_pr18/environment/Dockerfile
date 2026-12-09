FROM aweaiteam/denovoswe@sha256:05d1dc4c22aa7fc1757c189967bb731b5ce92c927317445eb72b05dd89127b7f
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pyvcd
USER 1000:1000
