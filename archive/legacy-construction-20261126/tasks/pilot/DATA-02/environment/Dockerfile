FROM m.daocloud.io/docker.io/library/node:22-bookworm-slim AS node_runtime

FROM python:3.12-slim-bookworm

COPY --from=node_runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node_runtime /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm

RUN apt-get -o Acquire::Retries=2 update \
    && apt-get -o Acquire::Retries=2 install -y --no-install-recommends curl procps libatomic1 git \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

ARG CLAUDE_CODE_VERSION=2.1.329
RUN npm install --global --registry=https://registry.npmmirror.com/ \
        --fetch-retries=1 --fetch-timeout=180000 --no-audit --no-fund \
        "@anthropic-ai/claude-code-linux-$(node -p 'process.arch')@${CLAUDE_CODE_VERSION}" \
        "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && claude --version \
    && npm cache clean --force

ARG CODEX_CLI_VERSION=0.171.0
RUN npm install --global --registry=https://registry.npmmirror.com/ \
        --fetch-retries=1 --fetch-timeout=180000 --no-audit --no-fund \
        "@openai/codex@${CODEX_CLI_VERSION}" \
    && codex --version \
    && npm cache clean --force

ARG OPENCODE_VERSION=1.19.6
RUN npm install --global --registry=https://registry.npmmirror.com/ \
        --fetch-retries=1 --fetch-timeout=180000 --no-audit --no-fund \
        "opencode-ai@${OPENCODE_VERSION}" \
    && opencode --version \
    && npm cache clean --force

WORKDIR /app

RUN pip install --no-cache-dir pathspec==0.12.1
COPY fixtures/ /fixtures/
