FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.pyparsing_1776_pyparsing.533adf47@sha256:a95d3178aaa2f97a30ef40b29ac2c77a1f5203d7f23793c408e6fff2c91bb3e7 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/pyparsing__pyparsing.533adf47.git 67714695f6a9f2531f2a6eea56adb5f5f2d2f28a; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "67714695f6a9f2531f2a6eea56adb5f5f2d2f28a"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "2d3c12287f4baff8083b44dafdfebdfad3e41ed5"
RUN set -euo pipefail; git -C /smith-source archive 2d3c12287f4baff8083b44dafdfebdfad3e41ed5 | tar -x -C /smith-export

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
COPY --from=starter /smith-export/ /testbed/
COPY --chmod=755 test.sh /tests/test.sh
COPY score.py config.json /tests/
RUN test -z "$(find /testbed -name .git -print -quit)"
COPY check_import.py /opt/smith/check_import.py
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py pyparsing
