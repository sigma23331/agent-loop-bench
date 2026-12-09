FROM agent-loop-batch50-lock:44a7ff6d2934d496
USER root
RUN rm -rf /app /tests /solution /root/.cache && mkdir -p /app/syscall /tmp/home
COPY starter.tar.gz /tmp/starter.tar.gz
COPY context.tar.gz /tmp/context.tar.gz
RUN tar xzf /tmp/starter.tar.gz -C /app/syscall && tar xzf /tmp/context.tar.gz -C /app && rm /tmp/starter.tar.gz /tmp/context.tar.gz && chown -R 1000:1000 /app /tmp/home
ENV PATH="/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app
USER 1000:1000
