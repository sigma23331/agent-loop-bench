FROM aweaiteam/denovoswe@sha256:dccf565316fb3c8bc4ca223ebc1c6703cc47076f96df622f88fea494569a1914
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/result
USER 1000:1000
