FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-8383527aaba1ae8fa9765e995a71a86c129ef626@sha256:f27ba966d38b0433317a652df92bb31a791b3136b01890d2db0eca7a632be736
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
