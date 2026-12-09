FROM aweaiteam/denovoswe@sha256:24c721af25b6aea846d7030d7262754d150b1272a111996e9b506c2ecda3e11e
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/envyaml
USER 1000:1000
