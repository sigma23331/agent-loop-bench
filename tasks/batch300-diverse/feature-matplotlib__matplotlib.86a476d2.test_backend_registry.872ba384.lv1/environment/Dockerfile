# syntax=docker/dockerfile:1
FROM libercoders/featurebench-specs_matplotlib-instance_1a84341f@sha256:6356bd09b20e4291aadfaa649146b3e59c57446ea2fcb36e959147b756bd5dbc
USER root
WORKDIR /testbed
RUN --mount=type=bind,source=setup.py,target=/tmp/setup.py,readonly \
    --mount=type=bind,source=feature-start.json,target=/tmp/feature-start.json,readonly \
    --mount=type=bind,source=masked-overlay.tar.gz,target=/tmp/feature-overlay.tar.gz,readonly \
    /opt/miniconda3/envs/testbed/bin/python /tmp/setup.py && install -d -o 1000 -g 1000 /tmp/harbor-agent && chown -R 1000:1000 /testbed
ENV PATH="/opt/miniconda3/envs/testbed/bin:$PATH" PYTHONPATH="/testbed/src:/testbed/lib:/testbed" HOME="/tmp/harbor-agent" PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
