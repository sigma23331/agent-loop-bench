FROM agent-loop-harbor-sympy-deps:20261126-batch8
USER root
COPY masked-overlay.tar.gz /tmp/overlay.tar.gz
COPY delete.json /tmp/delete.json
COPY sanitize.py /tmp/sanitize.py
RUN --mount=type=bind,from=task_source,source=/source.tar.gz,target=/tmp/source.tar.gz /opt/pytest-proj/.venv/bin/python /tmp/sanitize.py && mkdir -p /tmp/home && chown 1000:1000 /tmp/home
ENV PYTHONPATH="/testbed/src:/testbed" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /testbed
USER 1000:1000
