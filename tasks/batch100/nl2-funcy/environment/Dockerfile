FROM ghcr.io/multimodal-art-projection/nl2repobench/funcy:1.0
USER root
COPY target-modules.json /tmp/target-modules.json
COPY sanitize.py /tmp/sanitize.py
RUN --mount=type=bind,from=packaging_tools,target=/tmp/packaging-tools /usr/local/bin/python -c "import setuptools.build_meta, wheel" || /usr/local/bin/python -m pip install --no-deps --no-index --find-links=/tmp/packaging-tools setuptools==80.9.0 wheel==0.45.1
RUN /usr/local/bin/python /tmp/sanitize.py
ENV PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PIP_USE_PEP517=1
ENV PYTHONPATH="/workspace" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /workspace
USER 1000:1000
