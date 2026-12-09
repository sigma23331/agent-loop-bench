FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-f14374a51c153f64f313243f2df6ea4971db4e15@sha256:c8aaecf1103dc279258eae2ac5702e41f094f2efa310b1215612363408d277ad
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
