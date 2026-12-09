FROM agent-loop-batch50-lock:f16894a315dd7dfb
USER root
COPY --from=task_source /source.tar.gz /tmp/source.tar.gz
COPY sanitize.py /tmp/sanitize.py
RUN /usr/local/bin/python /tmp/sanitize.py && mkdir -p /tmp/home && chown 1000:1000 /tmp/home
ENV PYTHONPATH="/testbed/src:/testbed" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /testbed
USER 1000:1000
