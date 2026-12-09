FROM ghcr.io/multimodal-art-projection/nl2repobench/coverage_shield@sha256:78b52f4c9cbf18b368a958cb3b933727c0a30b064b1fa33492e887129565f4c9
USER root
COPY prepare.py settings.json packaging.json /opt/nl2-build/
COPY wheels /opt/nl2-build/wheels
RUN cd /tmp && /usr/local/bin/python -I /opt/nl2-build/prepare.py verifier && rm -rf /opt/nl2-build
ENV HOME=/tmp/nl2-home PYTHONDONTWRITEBYTECODE=1 PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1
WORKDIR /workspace
USER 1000:1000
