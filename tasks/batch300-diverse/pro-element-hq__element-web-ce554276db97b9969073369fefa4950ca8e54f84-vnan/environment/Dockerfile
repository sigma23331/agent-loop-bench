FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-ce554276db97b9969073369fefa4950ca8e54f84-vnan@sha256:838bdd124efbc050958c6e03d6bb8fe7f44c692a70ea27cb2ff588b2a185a998
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
