FROM aweaiteam/denovoswe@sha256:2ede7027196242ce3ee374dacd81ff47f34b01daf80bf143236bdffff29fde69
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/sphinx-pyproject
USER 1000:1000
