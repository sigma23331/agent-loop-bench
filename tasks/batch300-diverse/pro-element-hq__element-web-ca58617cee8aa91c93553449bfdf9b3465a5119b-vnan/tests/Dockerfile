FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-ca58617cee8aa91c93553449bfdf9b3465a5119b-vnan@sha256:fddf5817e8f223b59036b73c63fc121a7f4ccaf661d487f3232ce378796551cc
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
