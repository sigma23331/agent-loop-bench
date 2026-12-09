FROM ghcr.io/multimodal-art-projection/nl2repobench/sortedcontainers:1.0
USER root
COPY target-modules.json /tmp/target-modules.json
COPY sanitize.py /tmp/sanitize.py
RUN /usr/local/bin/python /tmp/sanitize.py
ENV PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PIP_USE_PEP517=1
ENV PYTHONPATH="/workspace" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /workspace
USER 1000:1000
