FROM python:3.12-slim
RUN python -m pip install --no-cache-dir --retries 1 --timeout 30 pytest==8.4.1 pytest-xdist pytest-timeout hypothesis packaging setuptools wheel pydantic-core==2.41.5 annotated-types typing-extensions typing-inspection email-validator tzdata dirty-equals eval-type-backport pytest-mock pytest-pretty pytest-examples faker pytest-benchmark pytest-codspeed pytest-run-parallel jsonschema pytz
RUN python -m pip install --no-cache-dir typing-extensions==4.14.1
