FROM aweaiteam/denovoswe@sha256:b6270db5aed528cd9e111bf01018435a0c297f5c1934c2e899516342b88bee95
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/formencode
USER 1000:1000
