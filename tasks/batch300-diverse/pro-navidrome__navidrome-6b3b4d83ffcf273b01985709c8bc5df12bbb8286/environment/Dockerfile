FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-6b3b4d83ffcf273b01985709c8bc5df12bbb8286@sha256:619be6eac43b64b9cbd64709bff5b3467b10cdf001ccc42337cb4b592d9a5d20
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
