FROM aweaiteam/denovoswe@sha256:83d6ef820512776b2b515285d01f9ec7c082aa94fa93292cf170b9e9120c7e38
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/td-client-python
USER 1000:1000
