FROM aweaiteam/denovoswe@sha256:664b8e86a55e61f33672909d290bdbf60188744f027f2b1f86ae3100555a5cee
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/amazon-textract-response-parser
USER 1000:1000
