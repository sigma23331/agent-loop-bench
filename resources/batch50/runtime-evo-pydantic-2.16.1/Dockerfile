FROM python:3.12-slim
USER root
RUN /usr/local/bin/python -m pip install --no-cache-dir --retries 1 --timeout 30 pytest==8.4.1 pytest-xdist pytest-timeout hypothesis setuptools wheel packaging pydantic-core==2.16.1 annotated-types typing-extensions email-validator dirty-equals pytest-mock faker pytest-benchmark jsonschema tzdata eval-type-backport
