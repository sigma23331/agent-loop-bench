FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-5ffba3406a7993d97ced4cc13658bee66150fcca@sha256:ae5c54ccc52d8d8e0af9923a1e6cadbfcff7e61caba485b046d45c7d9a2c0ddf
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
