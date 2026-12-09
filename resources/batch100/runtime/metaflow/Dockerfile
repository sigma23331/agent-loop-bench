FROM python:3.12-slim
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 pytest==8.4.1 pytest-xdist pytest-timeout pytest-cov hypothesis 'setuptools<81' wheel packaging requests boto3 'pandas<3' 'numpy<2' click pytest-mock
