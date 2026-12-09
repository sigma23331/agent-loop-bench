FROM ghcr.io/multimodal-art-projection/nl2repobench/autopep8@sha256:dbecf8fbccb83e9071ba33e16d127c2b0797c6f31372b9cbf40104b8ac9a66fe
USER root
COPY prepare.py settings.json packaging.json /opt/nl2-build/
COPY wheels /opt/nl2-build/wheels
RUN cd /tmp && /usr/local/bin/python -I /opt/nl2-build/prepare.py verifier && rm -rf /opt/nl2-build
ENV HOME=/tmp/nl2-home PYTHONDONTWRITEBYTECODE=1 PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1
WORKDIR /workspace
USER 1000:1000
