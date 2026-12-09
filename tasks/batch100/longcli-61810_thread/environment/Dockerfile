FROM agent-loop-batch50-riscv-deps:20261126
USER root
RUN rm -rf /app /tests /solution /root/.cache && mkdir -p /app/thread /tmp/home
COPY starter.tar.gz /tmp/starter.tar.gz
RUN tar xzf /tmp/starter.tar.gz -C /app/thread && rm /tmp/starter.tar.gz && chown -R 1000:1000 /app /tmp/home
ENV PATH="/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app
USER 1000:1000
