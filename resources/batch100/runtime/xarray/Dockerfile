FROM python:3.12-slim
RUN apt-get -o Acquire::Retries=3 update && apt-get install -y --no-install-recommends gcc g++ libc6-dev && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 pytest==8.4.1 pytest-xdist pytest-timeout pytest-cov hypothesis 'setuptools<81' wheel packaging 'numpy<2' 'pandas<3' scipy 'dask[array]' netCDF4 cftime 'zarr<3' h5netcdf bottleneck fsspec matplotlib
