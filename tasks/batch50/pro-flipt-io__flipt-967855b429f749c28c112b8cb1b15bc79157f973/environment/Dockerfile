FROM ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-967855b429f749c28c112b8cb1b15bc79157f973
USER root
RUN rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home
ENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app
USER 1000:1000
