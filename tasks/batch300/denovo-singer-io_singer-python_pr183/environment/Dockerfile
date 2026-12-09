FROM aweaiteam/denovoswe@sha256:1b4a5a40beb2e1ad8281aa5cfcbbc7f34909867d0a91bd503e94f04c9da6d042
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/singer-python
USER 1000:1000
