FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-cfd7571485186049c10c822f214d474f1edde8d1@sha256:87d7f92608068e8d087675e7def9fea933c3d583cd08f480b1890b4a3105dfb0
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
