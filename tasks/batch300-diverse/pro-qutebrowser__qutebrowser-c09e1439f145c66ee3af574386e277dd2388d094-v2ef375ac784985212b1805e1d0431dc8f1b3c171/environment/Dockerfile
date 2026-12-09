FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-c09e1439f145c66ee3af574386e277dd2388d094-v2ef375ac784985212b1805e1d0431dc8f1b3c171@sha256:f2d98fc1a5c7fdb7a90fb16001e8b79a5a9ff86b0290bbcfbfd9c274b40c6ddb
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
