FROM aweaiteam/denovoswe@sha256:e97034ec88da0192a9479e603baea98f94670f08efc96dd3a13c31e1f8ec2e8a
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/dunamai
USER 1000:1000
