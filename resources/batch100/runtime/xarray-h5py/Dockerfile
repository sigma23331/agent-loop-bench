FROM agent-loop-batch100-deps:xarray
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 h5py==3.12.1
