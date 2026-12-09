FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-cba6ebbd0707caa524ffee51c62b197f6122c902@sha256:303e62b020025ebfdcba1ba247b7113746f0a5ccf2d86db7e9d8efa6dc136d85
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
