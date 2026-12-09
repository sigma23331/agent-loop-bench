FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_internetarchive__openlibrary-30bc73a1395fba2300087c7f307e54bb5372b60a-v76304ecdb3a5954fcf13feb710e8c40fcf24b73c@sha256:332c1ee899bbc4a550564ae248734dbeafbc6e5331c34f2d05fa43d3679f7510
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
