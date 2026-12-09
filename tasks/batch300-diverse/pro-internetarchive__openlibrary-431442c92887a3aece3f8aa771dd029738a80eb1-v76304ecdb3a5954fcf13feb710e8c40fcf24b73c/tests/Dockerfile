FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_internetarchive__openlibrary-431442c92887a3aece3f8aa771dd029738a80eb1-v76304ecdb3a5954fcf13feb710e8c40fcf24b73c@sha256:546ebc11533ef1a8a54124f78d92bae7e2400643e2fdc0024ff58f3304319f01
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
