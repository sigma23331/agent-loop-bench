FROM python:3.12-slim
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 modin==0.27.1 'numpy<2' pytest==8.4.1 pytest-xdist pytest-mock pytest-timeout pytest-cov openpyxl scipy
