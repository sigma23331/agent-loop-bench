FROM python:3.12-slim
RUN apt-get -o Acquire::Retries=3 update && apt-get install -y --no-install-recommends gpg gpg-agent procps && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 pytest==8.4.1 pytest-json-ctrf==0.3.5
