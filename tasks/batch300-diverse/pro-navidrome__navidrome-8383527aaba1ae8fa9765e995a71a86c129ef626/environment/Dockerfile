FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-8383527aaba1ae8fa9765e995a71a86c129ef626@sha256:f27ba966d38b0433317a652df92bb31a791b3136b01890d2db0eca7a632be736
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
