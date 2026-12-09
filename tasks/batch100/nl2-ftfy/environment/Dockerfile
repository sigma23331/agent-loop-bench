FROM ghcr.io/multimodal-art-projection/nl2repobench/ftfy:1.0
USER root
COPY target-modules.json /tmp/target-modules.json
COPY sanitize.py /tmp/sanitize.py
RUN --mount=type=bind,from=packaging_tools,target=/tmp/packaging-tools if /usr/local/bin/python -c "import sys; assert sys.version_info >= (3,10)"; then /usr/local/bin/python -c "import setuptools.build_meta, wheel" || /usr/local/bin/python -m pip install --no-deps --no-index --find-links=/tmp/packaging-tools setuptools==80.9.0 wheel==0.45.1; elif /usr/local/bin/python -c "import sys; assert sys.version_info >= (3,8)"; then /usr/local/bin/python -m pip install --no-deps --no-index --find-links=/tmp/packaging-tools setuptools==67.8.0 wheel==0.42.0 importlib_metadata==6.7.0 zipp==3.15.0 typing_extensions==4.7.1; else /usr/local/bin/python -m pip install --no-deps --no-index --find-links=/tmp/packaging-tools pip==24.0 setuptools==67.8.0 wheel==0.42.0 importlib_metadata==6.7.0 zipp==3.15.0 typing_extensions==4.7.1; fi
RUN /usr/local/bin/python /tmp/sanitize.py
ENV PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PIP_USE_PEP517=1
ENV PYTHONPATH="/workspace" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /workspace
USER 1000:1000
