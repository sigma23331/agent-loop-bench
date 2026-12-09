FROM ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-1a9e74bfaf9a9db2a510dc14572d33ded6040a57-v2ef375ac784985212b1805e1d0431dc8f1b3c171
USER root
RUN rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home
ENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app
USER 1000:1000
