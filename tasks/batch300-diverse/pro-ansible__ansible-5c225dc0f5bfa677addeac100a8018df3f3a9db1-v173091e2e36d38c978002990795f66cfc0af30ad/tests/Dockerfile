FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_ansible__ansible-5c225dc0f5bfa677addeac100a8018df3f3a9db1-v173091e2e36d38c978002990795f66cfc0af30ad@sha256:229c138495122e3a9a8476154bbba2bb764ff5bf097e56c741e5e9bdaf3f6da4
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
