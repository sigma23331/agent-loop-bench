FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.scrapy_1776_scrapy.35212ec5@sha256:22ba568522f80d23e883519c4da06f476a1c6ce15d392fa1d67f874a8e012b60 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/scrapy__scrapy.35212ec5.git 9980f5d461f85a5a058163b678941f7f9e502847; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "9980f5d461f85a5a058163b678941f7f9e502847"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "0fc371fcf23b346a8731baa7d6030db6ebef4990"
RUN set -euo pipefail; git -C /smith-source archive 0fc371fcf23b346a8731baa7d6030db6ebef4990 | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.scrapy_1776_scrapy.35212ec5@sha256:22ba568522f80d23e883519c4da06f476a1c6ce15d392fa1d67f874a8e012b60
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py scrapy
