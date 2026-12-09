# syntax=docker/dockerfile:1
FROM libercoders/featurebench-specs_astropy-instance_493bb78b@sha256:4b5e7489d8bee8e20b53f94c74833e6d9ee0163673ac4a36eecb0372ef01fda2
USER root
WORKDIR /testbed
RUN --mount=type=bind,source=setup.py,target=/tmp/setup.py,readonly \
    --mount=type=bind,source=feature-start.json,target=/tmp/feature-start.json,readonly \
    --mount=type=bind,source=masked-overlay.tar.gz,target=/tmp/feature-overlay.tar.gz,readonly \
    /opt/miniconda3/envs/testbed/bin/python /tmp/setup.py && install -d -o 1000 -g 1000 /tmp/harbor-agent && chown -R 1000:1000 /testbed
ENV PATH="/opt/miniconda3/envs/testbed/bin:$PATH" PYTHONPATH="/testbed/src:/testbed/lib:/testbed" HOME="/tmp/harbor-agent" PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
