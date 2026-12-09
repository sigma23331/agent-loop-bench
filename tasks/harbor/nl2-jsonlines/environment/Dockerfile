FROM ghcr.io/multimodal-art-projection/nl2repobench/jsonlines:1.0
USER root
COPY build-spec.json /tmp/harbor-build-spec.json
COPY sanitize.py /tmp/harbor-sanitize.py
RUN /usr/local/bin/python /tmp/harbor-sanitize.py
ENV PATH="/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin" PYTHONPATH="/workspace" PYTHONDONTWRITEBYTECODE="1" HOME="/tmp/home"
RUN mkdir -p /tmp/home && chown 1000:1000 /tmp/home
WORKDIR /workspace
USER 1000:1000
