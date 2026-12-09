FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-27139ca68eb075a4438c18fca184887002a4ffbc-vnan@sha256:321aba556aa0cfe3236987016708c35080df91797da17c3c3bc197ea8c75636c
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
