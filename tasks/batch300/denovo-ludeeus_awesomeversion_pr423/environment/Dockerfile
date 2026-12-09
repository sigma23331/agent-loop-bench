FROM aweaiteam/denovoswe@sha256:d109890ecf48278f5baa1e73426905a62d569f92e403711e1e526b4ec762e2e2
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/awesomeversion
USER 1000:1000
