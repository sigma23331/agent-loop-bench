FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.gruns_1776_icecream.f76fef56@sha256:3cf1121749e2b8a84b1ebe4a55c8797c002a86d27b92790e0c80cecf85d04f6c AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/gruns__icecream.f76fef56.git 171494db6dda0c3f382f2e02cbee3ec91c7df9c4; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "171494db6dda0c3f382f2e02cbee3ec91c7df9c4"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "aafd2d6eba0ccfe7bcf9ae85e2d8ddf3baf4a02d"
RUN set -euo pipefail; git -C /smith-source archive FETCH_HEAD | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.gruns_1776_icecream.f76fef56@sha256:3cf1121749e2b8a84b1ebe4a55c8797c002a86d27b92790e0c80cecf85d04f6c
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    rm -rf /testbed /root/.cache/pip /root/.cache/uv /opt/miniconda3/pkgs; \
    groupadd -g 18370 smith; \
    useradd -m -u 18370 -g 18370 -s /bin/bash smith; \
    install -d -m 755 /opt/smith; \
    command -v runuser; \
    test -x /opt/miniconda3/envs/testbed/bin/python
WORKDIR /testbed
ENV PATH="/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:$PATH"
COPY --from=starter --chown=18370:18370 /smith-export/ /testbed/
COPY --chmod=755 collect.sh /opt/smith/collect.sh
RUN set -euo pipefail; \
    test -z "$(find /testbed -name .git -print -quit)"; \
    chown -R smith:smith /testbed; \
    runuser -u smith -- git -C /testbed init; \
    runuser -u smith -- git -C /testbed add --force --all; \
    runuser -u smith -- git -C /testbed -c user.name=Starter -c user.email=starter@local -c commit.gpgsign=false commit -qm starter; \
    runuser -u smith -- git -C /testbed rev-parse HEAD > /opt/smith/baseline; \
    chmod 444 /opt/smith/baseline
USER smith
COPY check_import.py /opt/smith/check_import.py
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py icecream
