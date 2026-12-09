FROM ghcr.io/multimodal-art-projection/nl2repobench/tsfresh@sha256:8f94130037f814033e7632fc4e3271b171e3c69b1d7fd795e7b3010ec477b950
USER root
COPY prepare.py settings.json packaging.json /opt/nl2-build/
COPY wheels /opt/nl2-build/wheels
RUN cd /tmp && /usr/local/bin/python -I /opt/nl2-build/prepare.py verifier && rm -rf /opt/nl2-build
ENV HOME=/tmp/nl2-home PYTHONDONTWRITEBYTECODE=1 PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1
WORKDIR /workspace
USER 1000:1000
