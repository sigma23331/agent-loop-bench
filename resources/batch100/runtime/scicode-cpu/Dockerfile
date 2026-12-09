FROM python:3.12-slim
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 numpy==1.26.4 scipy==1.13.1 h5py==3.12.1 sympy==1.13.3
