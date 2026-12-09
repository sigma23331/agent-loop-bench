FROM aweaiteam/denovoswe@sha256:ce745f57368d65859a70ca9dcd48f90b1b906d5fac3876802c5a66e24f0c445d
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/handcalcs
USER 1000:1000
