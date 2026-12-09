FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_ansible__ansible-e64c6c1ca50d7d26a8e7747d8eb87642e767cd74-v0f01c69f1e2528b935359cfe578530722bca2c59@sha256:fdf992955806b982e0cff01e0867c99ddaa2113995cd98113ac8f99df1d1f4ef
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
