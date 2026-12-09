FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.jsvine_1776_pdfplumber.02ff4313@sha256:eb85075e1f4d7681121842ec978b83c2859d2bed0aa0c1aaa794a857e1f95070 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/jsvine__pdfplumber.02ff4313.git d16d2ca58242030c4e613480568e9b01f0824bf8; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "d16d2ca58242030c4e613480568e9b01f0824bf8"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "f35c49846f055125d75be869d3243a9ed5ec603c"
RUN set -euo pipefail; git -C /smith-source archive FETCH_HEAD | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.jsvine_1776_pdfplumber.02ff4313@sha256:eb85075e1f4d7681121842ec978b83c2859d2bed0aa0c1aaa794a857e1f95070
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py pdfplumber
