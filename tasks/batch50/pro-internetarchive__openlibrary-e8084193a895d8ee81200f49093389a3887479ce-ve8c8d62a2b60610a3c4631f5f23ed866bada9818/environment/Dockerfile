FROM ghcr.io/scaleapi/swe-bench_pro-v2:instance_internetarchive__openlibrary-e8084193a895d8ee81200f49093389a3887479ce-ve8c8d62a2b60610a3c4631f5f23ed866bada9818
USER root
RUN rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home
ENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app
USER 1000:1000
