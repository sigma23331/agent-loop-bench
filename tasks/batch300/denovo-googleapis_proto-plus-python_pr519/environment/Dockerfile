FROM aweaiteam/denovoswe@sha256:228457f768d6153e1f629819839760af08708103eb893602b06be47daf0d2b7c
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/proto-plus-python
USER 1000:1000
