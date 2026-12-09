FROM aweaiteam/denovoswe@sha256:a593fcb9e4645605c3a49d1219aa23ce9158c6de51286db142bcee385182a21a
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/geojson-pydantic
USER 1000:1000
