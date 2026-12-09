FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-de90152a7173039677ac808f5bfb1e644d761336@sha256:2790f3b6f6faa170cd78804b782e76e9bf0efec666882b68c53d3dd279e655d0
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
