FROM aweaiteam/denovoswe@sha256:508eb930ca92bc2df1ab4833446c8e864ee576806b696e712b151618586ba58f
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/aws-embedded-metrics-python
USER 1000:1000
