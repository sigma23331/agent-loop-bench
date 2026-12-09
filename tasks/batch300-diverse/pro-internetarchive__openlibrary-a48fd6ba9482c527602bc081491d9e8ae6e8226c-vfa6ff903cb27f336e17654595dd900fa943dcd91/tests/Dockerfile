FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_internetarchive__openlibrary-a48fd6ba9482c527602bc081491d9e8ae6e8226c-vfa6ff903cb27f336e17654595dd900fa943dcd91@sha256:0b94ba783c6b2431a9db74374a4b7efeb8bcc60c6792e3fff70a0d374dacd0ad
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
