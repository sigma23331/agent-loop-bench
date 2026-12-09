# syntax=docker/dockerfile:1
FROM libercoders/featurebench-specs_pytorch_lightning-instance_83799db4@sha256:cc9cc0e9b5bdf7a86b8dad6ec7b1c56ae8141eef3563ba3ad9589810c0700fdc
USER root
WORKDIR /testbed
RUN --mount=type=bind,source=setup.py,target=/tmp/setup.py,readonly \
    --mount=type=bind,source=feature-start.json,target=/tmp/feature-start.json,readonly \
    --mount=type=bind,source=masked-overlay.tar.gz,target=/tmp/feature-overlay.tar.gz,readonly \
    /opt/miniconda3/envs/testbed/bin/python /tmp/setup.py && install -d -o 1000 -g 1000 /tmp/harbor-agent && chown -R 1000:1000 /testbed
ENV PATH="/opt/miniconda3/envs/testbed/bin:$PATH" PYTHONPATH="/testbed/src:/testbed/lib:/testbed" HOME="/tmp/harbor-agent" PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
