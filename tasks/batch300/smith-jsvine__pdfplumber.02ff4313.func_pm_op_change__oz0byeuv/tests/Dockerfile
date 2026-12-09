FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.jsvine_1776_pdfplumber.02ff4313@sha256:eb85075e1f4d7681121842ec978b83c2859d2bed0aa0c1aaa794a857e1f95070 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/jsvine__pdfplumber.02ff4313.git e979dcf8bbd5a35b88efb2b176ad936d4eaa6262; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "e979dcf8bbd5a35b88efb2b176ad936d4eaa6262"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "6b43f29b98a2bb82b0913cc51e27d856f68da7ef"
RUN set -euo pipefail; git -C /smith-source archive 6b43f29b98a2bb82b0913cc51e27d856f68da7ef | tar -x -C /smith-export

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
