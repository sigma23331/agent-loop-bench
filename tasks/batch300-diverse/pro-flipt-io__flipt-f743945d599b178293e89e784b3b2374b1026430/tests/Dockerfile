FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-f743945d599b178293e89e784b3b2374b1026430@sha256:c333d71c225ba19d598ab347e454cb4adcc894bb2ad187338dcb6f9750544221
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
