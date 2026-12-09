FROM python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
USER root
RUN python -m pip install --no-cache-dir --retries 3 --timeout 35 numpy==1.26.4 scipy==1.13.1 h5py==3.12.1 sympy==1.13.3
RUN mkdir -p /app /tmp/scicode-home && chown 1000:1000 /app /tmp/scicode-home
ENV HOME=/tmp/scicode-home PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
USER 1000:1000
