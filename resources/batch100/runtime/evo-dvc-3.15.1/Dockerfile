FROM python:3.12-slim
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 'dvc[s3,ssh,gs,azure]==3.15.1' pytest==8.4.1 pytest-xdist pytest-mock pytest-timeout pytest-cov pytest-test-utils 'moto[s3]' mock pytest-benchmark pytest-lazy-fixtures
