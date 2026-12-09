FROM m.daocloud.io/docker.io/library/node:22-bookworm-slim

RUN apt-get -o Acquire::Retries=2 update \
    && apt-get -o Acquire::Retries=2 install -y --no-install-recommends chromium \
    && rm -rf /var/lib/apt/lists/*

ARG CLAUDE_CODE_VERSION=2.1.329
RUN npm install --global --registry=https://registry.npmmirror.com/ \
        --fetch-retries=1 --fetch-timeout=180000 --no-audit --no-fund \
        "@anthropic-ai/claude-code-linux-$(node -p 'process.arch')@${CLAUDE_CODE_VERSION}" \
        "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && npm install --prefix /opt/web-verifier --registry=https://registry.npmmirror.com/ \
        --fetch-retries=1 --fetch-timeout=180000 --no-audit --no-fund playwright-core@1.65.1 \
    && chromium --version \
    && claude --version \
    && npm cache clean --force

WORKDIR /app
# Node supplies normal trusted CA roots; ranges tolerate short-lived proxy connections.
COPY install-font.cjs /tmp/install-font.cjs
RUN node /tmp/install-font.cjs \
    && dpkg -i /tmp/fonts-noto-cjk.deb \
    && rm /tmp/fonts-noto-cjk.deb /tmp/install-font.cjs
COPY neighborhoods.json /fixtures/neighborhoods.json
