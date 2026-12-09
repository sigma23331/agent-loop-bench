# Add the two pinned Linux harnesses from the tested smoke image.
FROM agent-loop-cli-smoke:local AS harnesses
FROM agent-loop-bench-web-01-preflight:latest
COPY --from=harnesses /usr/local/lib/node_modules/@openai/codex /usr/local/lib/node_modules/@openai/codex
COPY --from=harnesses /usr/local/lib/node_modules/opencode-ai /usr/local/lib/node_modules/opencode-ai
RUN ln -s ../lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex \
    && ln -s ../lib/node_modules/opencode-ai/bin/opencode.exe /usr/local/bin/opencode \
    && codex --version && opencode --version
