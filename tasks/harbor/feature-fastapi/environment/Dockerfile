FROM agent-loop-harbor-fastapi-deps:20261126-batch8
USER root
COPY --from=task_source / /testbed/
COPY build-spec.json /tmp/harbor-build-spec.json
COPY sanitize.py /tmp/harbor-sanitize.py
RUN /opt/pytest-proj/.venv/bin/python /tmp/harbor-sanitize.py
ENV PATH="/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin" PYTHONPATH="/testbed" PYTHONDONTWRITEBYTECODE="1" HOME="/tmp/home"
RUN mkdir -p /tmp/home && chown 1000:1000 /tmp/home
WORKDIR /testbed
USER 1000:1000
