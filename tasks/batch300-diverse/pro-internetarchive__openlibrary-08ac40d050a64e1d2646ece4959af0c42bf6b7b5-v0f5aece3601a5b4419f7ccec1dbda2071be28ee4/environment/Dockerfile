FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_internetarchive__openlibrary-08ac40d050a64e1d2646ece4959af0c42bf6b7b5-v0f5aece3601a5b4419f7ccec1dbda2071be28ee4@sha256:d0cf406415ea88945fd23e4f050cb6df2e4f7f3faf8f0364d9d82ac4e524d8af
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
