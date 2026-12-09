FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-b530a3db50cb33e5064464addbcbef1465856ce6@sha256:0c430b5fd9e1a96687b8406aad4a56bcfddd28e605b79f5e3f42f6a62649d658
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
