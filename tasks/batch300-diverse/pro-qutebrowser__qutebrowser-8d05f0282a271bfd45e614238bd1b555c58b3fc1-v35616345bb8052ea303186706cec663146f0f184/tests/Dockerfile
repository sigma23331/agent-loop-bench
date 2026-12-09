FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-8d05f0282a271bfd45e614238bd1b555c58b3fc1-v35616345bb8052ea303186706cec663146f0f184@sha256:a00a16049562db79b767120bb1717e86d895bf0863986fb0e314ce6fad5b2971
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
