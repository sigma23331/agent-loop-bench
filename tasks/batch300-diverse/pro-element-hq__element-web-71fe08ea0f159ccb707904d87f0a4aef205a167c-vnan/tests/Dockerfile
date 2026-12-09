FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-71fe08ea0f159ccb707904d87f0a4aef205a167c-vnan@sha256:bbf6f41162557e726c83bec97d5a2b82f09c076b9e8b672bb7b57ebf4f615706
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
