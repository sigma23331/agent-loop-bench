FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-fea33d607fde83cf505b228238cf365936437a63-v9f8e9d96c85c85a605e382f1510bd08563afc566@sha256:ecbfd7c6b20b89fcf16f909b929ce94a7a832580aa5a52cc00458e8dd415a5cb
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
