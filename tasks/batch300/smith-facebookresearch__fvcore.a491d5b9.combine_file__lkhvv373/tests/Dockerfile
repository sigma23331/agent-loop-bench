FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.facebookresearch_1776_fvcore.a491d5b9@sha256:2e35005df8560abd2d1c7797f3d9d6d0e98ef12a3b2e18a05d7d5720364f3902 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/facebookresearch__fvcore.a491d5b9.git bac30a7dc89c34edc40d784502ead564b6644ebc; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "bac30a7dc89c34edc40d784502ead564b6644ebc"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "0db04bc88ef6643a686011a2966c066e10981181"
RUN set -euo pipefail; git -C /smith-source archive 0db04bc88ef6643a686011a2966c066e10981181 | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.facebookresearch_1776_fvcore.a491d5b9@sha256:2e35005df8560abd2d1c7797f3d9d6d0e98ef12a3b2e18a05d7d5720364f3902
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py fvcore
