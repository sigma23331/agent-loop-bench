FROM agent-loop-batch50-lock:9ea90c7ae55f108d
USER root
COPY target-modules.json /tmp/target-modules.json
COPY sanitize.py /tmp/sanitize.py
RUN /usr/local/bin/python /tmp/sanitize.py
ENV PYTHONPATH="/workspace" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /workspace
USER 1000:1000
