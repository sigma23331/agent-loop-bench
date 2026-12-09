FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.instagram_1776_monkeytype.70c3acf6@sha256:27c699457657446fe0af2e42fc5590031c160cb5c30b76750a606884659adc82 AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \
    git init /smith-source; \
    git -C /smith-source fetch --depth=2 --no-tags https://github.com/swesmith/Instagram__MonkeyType.70c3acf6.git 5e62fe89438d2190298bfd8bd3d15988b4580f11; \
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "5e62fe89438d2190298bfd8bd3d15988b4580f11"; \
    mkdir /smith-export
RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "dccc943bcacc3f35e40f252c6731f6a8256c1699"
RUN set -euo pipefail; git -C /smith-source archive dccc943bcacc3f35e40f252c6731f6a8256c1699 | tar -x -C /smith-export

FROM --platform=linux/amd64 jyangballin/swesmith.x86_64.instagram_1776_monkeytype.70c3acf6@sha256:27c699457657446fe0af2e42fc5590031c160cb5c30b76750a606884659adc82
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
RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py monkeytype
