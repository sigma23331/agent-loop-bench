FROM ghcr.io/multimodal-art-projection/nl2repobench/pythonprojecttemplate@sha256:a5623b41263e82ee18f602b1cb5b2d511720dfcfd8c8db26d07ebbef97eb8f71
USER root
COPY prepare.py settings.json packaging.json /opt/nl2-build/
COPY wheels /opt/nl2-build/wheels
RUN cd /tmp && /usr/local/bin/python -I /opt/nl2-build/prepare.py verifier && rm -rf /opt/nl2-build
ENV HOME=/tmp/nl2-home PYTHONDONTWRITEBYTECODE=1 PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1
WORKDIR /workspace
USER 1000:1000
