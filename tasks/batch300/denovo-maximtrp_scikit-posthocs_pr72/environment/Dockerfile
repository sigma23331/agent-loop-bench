FROM aweaiteam/denovoswe@sha256:5a0293c1d375c0d4aa09dbea223e42176f597072e69d5d244bd92856aeac75ad
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/scikit-posthocs
USER 1000:1000
