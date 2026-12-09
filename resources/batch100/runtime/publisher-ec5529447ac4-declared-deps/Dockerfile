FROM --platform=linux/amd64 agent-loop-batch100-deps:publisher-ec5529447ac4
RUN /opt/miniconda3/envs/testbed/bin/python -m pip download --no-deps --retries 3 --timeout 30 --dest /opt/dvc-release-wheels dvc-data==3.11.0 dvc-objects==4.0.1 scmrepo==3.0.0 \
    && /opt/miniconda3/envs/testbed/bin/python -m pip install --no-deps --retries 3 --timeout 30 pygit2==1.14.1 \
    && /opt/miniconda3/envs/testbed/bin/python -c 'import pygit2; assert pygit2.GIT_OBJ_COMMIT == 1'
