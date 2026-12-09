FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-de90152a7173039677ac808f5bfb1e644d761336@sha256:2790f3b6f6faa170cd78804b782e76e9bf0efec666882b68c53d3dd279e655d0
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
