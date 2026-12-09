FROM --platform=linux/amd64 xingyaoww/sweb.eval.x86_64.pydantic_s_pydantic-9214@sha256:96e382c93a7e877a2602b4c7c4654e23c706c3dd62251ade31215db3771c99bd
USER root
COPY starter.tar.gz /tmp/source.tar.gz
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; rm -rf /app /testbed /tests /solution /root/.cache; mkdir -p /testbed /opt/diverse; \
    tar -xzf /tmp/source.tar.gz --strip-components=1 -C /testbed; rm /tmp/source.tar.gz; \
    py=/opt/miniconda3/envs/testbed/bin/python; if [ ! -x "$py" ]; then py="$(command -v python)"; fi; \
    ln -s "$py" /opt/diverse/evo-python; \
    git -C /testbed init; git -C /testbed add -A; \
    git -C /testbed -c user.name=Starter -c user.email=starter@local -c commit.gpgsign=false commit -qm starter; \
    git -C /testbed rev-parse HEAD > /opt/diverse/base-commit
ENV PYTHONPATH="/testbed/src:/testbed" PATH="/opt/miniconda3/envs/testbed/bin:$PATH"
WORKDIR /testbed
