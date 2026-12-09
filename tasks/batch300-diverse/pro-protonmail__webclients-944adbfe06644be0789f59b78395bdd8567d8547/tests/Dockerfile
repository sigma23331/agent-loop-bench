FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-944adbfe06644be0789f59b78395bdd8567d8547@sha256:8f2bec714ebaeca5db3e8a6ffb433e562db4d10b678301b44d06c64c8d542a25
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
