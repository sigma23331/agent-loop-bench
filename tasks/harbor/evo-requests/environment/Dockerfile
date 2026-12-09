FROM reference-bench-audit-evo-requests:20261126
USER root
COPY sanitize.py /tmp/harbor-sanitize.py
RUN /opt/miniconda3/envs/testbed/bin/python /tmp/harbor-sanitize.py && rm /tmp/harbor-sanitize.py
ENV PATH="/opt/miniconda3/envs/testbed/bin:/usr/local/bin:/usr/bin:/bin" PYTHONPATH="/testbed" PYTHONDONTWRITEBYTECODE="1" HOME="/tmp/home"
RUN mkdir -p /tmp/home && chown 1000:1000 /tmp/home
WORKDIR /testbed
USER 1000:1000
