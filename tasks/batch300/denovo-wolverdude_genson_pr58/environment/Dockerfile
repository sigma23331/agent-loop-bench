FROM aweaiteam/denovoswe@sha256:be280bead108347a951089fc1eac5b6cc133bed635c67aa5576f9765d483044f
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/genson
USER 1000:1000
