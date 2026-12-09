FROM ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-f1bc91a1b999656dbdb2495ccb57bf2105b84920
USER root
RUN rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home
ENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app
USER 1000:1000
