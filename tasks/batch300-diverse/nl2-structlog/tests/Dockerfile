FROM ghcr.io/multimodal-art-projection/nl2repobench/structlog@sha256:ad5c6ff2b6ddd2a7f463b9e31dcd8c201e6f17092eb9c28cd77a4c62421d9d1b
USER root
COPY prepare.py settings.json packaging.json /opt/nl2-build/
COPY wheels /opt/nl2-build/wheels
RUN cd /tmp && /usr/local/bin/python -I /opt/nl2-build/prepare.py verifier && rm -rf /opt/nl2-build
ENV HOME=/tmp/nl2-home PYTHONDONTWRITEBYTECODE=1 PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1
WORKDIR /workspace
USER 1000:1000
