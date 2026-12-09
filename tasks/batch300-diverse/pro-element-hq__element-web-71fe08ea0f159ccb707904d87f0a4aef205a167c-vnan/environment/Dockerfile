FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-71fe08ea0f159ccb707904d87f0a4aef205a167c-vnan@sha256:bbf6f41162557e726c83bec97d5a2b82f09c076b9e8b672bb7b57ebf4f615706
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
