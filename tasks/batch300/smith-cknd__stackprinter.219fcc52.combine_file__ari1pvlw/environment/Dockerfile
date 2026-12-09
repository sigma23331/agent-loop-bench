FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.cknd_1776_stackprinter.219fcc52@sha256:d9e850c047b2555c62b1105db939c00d298f90985a1516dd75839fc7d7247de8 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/cknd__stackprinter.219fcc52.git bc0c57e3f656de7bad8c2af7680d75b8e276454c; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "bc0c57e3f656de7bad8c2af7680d75b8e276454c"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "554f4dfed1ccad57c8a8b7018f934b6f896ee542"
RUN set -euo pipefail; git -C /smith-source archive FETCH_HEAD | tar -x -C /smith-export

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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py stackprinter
