FROM agent-loop-batch100-deps:evo-pydantic-2.18.2
RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip python -m pip install --retries 3 --timeout 35 cloudpickle==3.0.0
