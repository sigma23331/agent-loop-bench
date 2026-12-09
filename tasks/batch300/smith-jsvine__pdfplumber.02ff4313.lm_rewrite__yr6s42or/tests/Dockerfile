FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.jsvine_1776_pdfplumber.02ff4313@sha256:eb85075e1f4d7681121842ec978b83c2859d2bed0aa0c1aaa794a857e1f95070 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/jsvine__pdfplumber.02ff4313.git e83a374b6371cb76cc8d8b94a90d0fa91f326198; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "e83a374b6371cb76cc8d8b94a90d0fa91f326198"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "5e9748ce6df21a5fd52aca5d7b9618903a5e13b2"
RUN set -euo pipefail; git -C /smith-source archive 5e9748ce6df21a5fd52aca5d7b9618903a5e13b2 | tar -x -C /smith-export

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
COPY --from=starter /smith-export/ /testbed/
COPY --chmod=755 test.sh /tests/test.sh
COPY score.py config.json /tests/
RUN test -z "$(find /testbed -name .git -print -quit)"
COPY check_import.py /opt/smith/check_import.py
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py pdfplumber
