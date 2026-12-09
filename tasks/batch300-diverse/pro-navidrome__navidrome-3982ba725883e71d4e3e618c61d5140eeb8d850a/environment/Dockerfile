FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-3982ba725883e71d4e3e618c61d5140eeb8d850a@sha256:9308e08726041f9823b4834b8746371d285a8fca1dbc107d0532f379347d29ae
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
