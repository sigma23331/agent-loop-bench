FROM aweaiteam/denovoswe@sha256:eaac2084b492cb1989aeb3a6cf8686a1be91d875b42a54414f58627dcccb14ce
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/pydlm
USER 1000:1000
