FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.gruns_1776_furl.da386f68@sha256:41d6849858d328f3d14ec84863254b4ed442d6af13469ecda1890a68f6d46ce9 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/gruns__furl.da386f68.git 0657df48e74643143a52c874e570a8da40be6a0c; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "0657df48e74643143a52c874e570a8da40be6a0c"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "b224041d9fff3c7b82b3c425a1cc510a2273541e"
RUN set -euo pipefail; git -C /smith-source archive b224041d9fff3c7b82b3c425a1cc510a2273541e | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.gruns_1776_furl.da386f68@sha256:41d6849858d328f3d14ec84863254b4ed442d6af13469ecda1890a68f6d46ce9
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py furl
