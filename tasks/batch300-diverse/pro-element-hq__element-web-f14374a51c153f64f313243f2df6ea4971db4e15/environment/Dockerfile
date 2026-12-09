FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-f14374a51c153f64f313243f2df6ea4971db4e15@sha256:c8aaecf1103dc279258eae2ac5702e41f094f2efa310b1215612363408d277ad
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
