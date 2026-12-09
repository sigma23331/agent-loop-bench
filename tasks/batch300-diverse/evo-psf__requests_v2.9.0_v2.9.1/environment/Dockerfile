FROM --platform=linux/amd64 ghcr.io/epoch-research/swe-bench.eval.x86_64.psf__requests-2931@sha256:99b2aa0435b2818c2c301cdfb927ce2a348d6647d9a21a3a7942038168e6278a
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
