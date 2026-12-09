FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.cknd_1776_stackprinter.219fcc52@sha256:d9e850c047b2555c62b1105db939c00d298f90985a1516dd75839fc7d7247de8 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/cknd__stackprinter.219fcc52.git 70a39079d88c2dddb3be3af259e9dbdc45cec2ec; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "70a39079d88c2dddb3be3af259e9dbdc45cec2ec"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "afd6e6e4214508d6a1cc7516001520654424b2f8"
RUN set -euo pipefail; git -C /smith-source archive afd6e6e4214508d6a1cc7516001520654424b2f8 | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.cknd_1776_stackprinter.219fcc52@sha256:d9e850c047b2555c62b1105db939c00d298f90985a1516dd75839fc7d7247de8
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py stackprinter
