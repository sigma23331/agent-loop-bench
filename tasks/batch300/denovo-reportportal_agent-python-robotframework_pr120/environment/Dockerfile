FROM aweaiteam/denovoswe@sha256:6b1527002a4f37efc5191f449569edbe3c473e64e3c3df3ee709e3900378d7af
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/agent-python-robotframework
USER 1000:1000
