FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-29d3f9db40c83434d0e3cc082af8baec64c391a9@sha256:4a97ca2347ca33d5095182bc77dfed7fe57823191a38afc1e7b7b47f988450ac
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
