FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.pyparsing_1776_pyparsing.533adf47@sha256:a95d3178aaa2f97a30ef40b29ac2c77a1f5203d7f23793c408e6fff2c91bb3e7 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/pyparsing__pyparsing.533adf47.git c5357cdf05e1b17b082eeb5d2295068a02060bad; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "c5357cdf05e1b17b082eeb5d2295068a02060bad"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "b6921ec32a49a8a3669307291ec83b18a230288a"
RUN set -euo pipefail; git -C /smith-source archive FETCH_HEAD | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.pyparsing_1776_pyparsing.533adf47@sha256:a95d3178aaa2f97a30ef40b29ac2c77a1f5203d7f23793c408e6fff2c91bb3e7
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py pyparsing
