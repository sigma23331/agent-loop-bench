FROM agent-loop-batch100-deps:xarray-h5py
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 pytest-mypy-plugins pytest-env pytest-asyncio jinja2
