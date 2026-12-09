FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-1501eb765873b2884b6f1944fd242ecfc9d6b103@sha256:a4d312571a4242c3ab4d63001cde22821b28e11bb89a8c91c84bf4cca4304de7
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
