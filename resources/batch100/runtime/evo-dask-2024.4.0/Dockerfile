FROM python:3.12-slim
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 'dask[dataframe,array,distributed]==2024.4.0' 'numpy<2' 'pandas<3' pytest==8.4.1 pytest-xdist pytest-mock pytest-timeout pytest-cov scipy 'bokeh<3' psutil hypothesis s3fs numba
