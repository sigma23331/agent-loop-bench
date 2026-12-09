FROM aweaiteam/denovoswe@sha256:c6cf69cb472b9781578ad691092d04de80f9e2fe0be7f505900e3ea096c1926b
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/observable
USER 1000:1000
