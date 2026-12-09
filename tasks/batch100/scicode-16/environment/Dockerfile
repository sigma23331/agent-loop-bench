FROM agent-loop-batch100-deps:scicode-cpu
USER root
RUN mkdir -p /app /tmp/home && chown 1000:1000 /app /tmp/home
ENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
USER 1000:1000
