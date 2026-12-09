FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-2f66db85455f4b22a47ffd853738f679b439593c@sha256:990b22aeb2c4c55a5f84ef5e9e163eb65b6027eb188770838b2367066f122009
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
