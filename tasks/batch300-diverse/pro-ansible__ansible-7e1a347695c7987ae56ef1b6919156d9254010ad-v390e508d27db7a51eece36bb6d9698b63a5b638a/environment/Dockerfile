FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_ansible__ansible-7e1a347695c7987ae56ef1b6919156d9254010ad-v390e508d27db7a51eece36bb6d9698b63a5b638a@sha256:0a5360eb6e59a37ea947ff041fdbe95bdb7a35e6e0999d7fd3c65de3d339505e
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \
    git config --global --add safe.directory "$repo"; \
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \
    rm -rf /tests /solution /root/.cache
