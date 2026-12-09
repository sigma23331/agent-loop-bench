FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_ansible__ansible-5e369604e1930b1a2e071fecd7ec5276ebd12cb1-v0f01c69f1e2528b935359cfe578530722bca2c59@sha256:4ae5e2cddcd78eec00891fb431c1b163cc99bb22caa06199d650c6dc66bc2a95
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
