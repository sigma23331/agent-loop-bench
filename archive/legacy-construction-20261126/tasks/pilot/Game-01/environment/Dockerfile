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
COPY coloring.json /fixtures/coloring.json
