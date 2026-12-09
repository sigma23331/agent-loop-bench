FROM python:3.12-slim
RUN python -m pip install --no-cache-dir --retries 1 --timeout 30 pytest==8.4.1 pytest-xdist pytest-timeout hypothesis packaging setuptools wheel sphinxcontrib-applehelp sphinxcontrib-devhelp sphinxcontrib-htmlhelp sphinxcontrib-jsmath sphinxcontrib-qthelp sphinxcontrib-serializinghtml 'docutils>=0.20,<0.22' Jinja2 Pygments requests babel alabaster imagesize snowballstemmer roman-numerals-py typing_extensions defusedxml Cython
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
