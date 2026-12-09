FROM aweaiteam/denovoswe@sha256:b991288f8ec7ca972565f2bd8ca308888cd86e276c08bf5eceace3f3c2f8c4f7
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace/git-machete
USER 1000:1000
