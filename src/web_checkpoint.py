"""Release the shared-report assignment after the public v1 browser check."""

CHECKPOINT = "/app/.checkpoint/report.json"
PENDING_CHECKPOINT = "/app/.checkpoint/pending.json"
TASK_ID = "Web-01-STAGED"


def install_checkpoint(task, directory, recorder):
    from harbor.agents.installed.claude_code import ClaudeCode

    original = ClaudeCode.run
    later = task / "stages/shared.md"

    async def run(agent, instruction, environment, context):
        async def resume(message):
            agent._resume = True
            try:
                await original(agent, message, environment, context)
            finally:
                agent._resume = False

        recorder.record("delivery_started", delivery="single_editor")
        await original(agent, instruction, environment, context)
        for attempt in range(1, 4):
            await environment.download_file(
                (agent.environment_logs_dir / "claude-code.txt").as_posix(),
                directory / f"phase1-attempt-{attempt}-claude-code.jsonl",
            )
            command = (
                f"mkdir -p /app/.checkpoint /tmp/web-checkpoint-logs && rm -f {PENDING_CHECKPOINT} && "
                f"WEB_CHECK_LOG=/tmp/web-checkpoint-logs node /fixtures/checkpoint.cjs {PENDING_CHECKPOINT} && "
                f"mv {PENDING_CHECKPOINT} {CHECKPOINT}"
            )
            result = await environment.exec(command, timeout_sec=70)
            code = result.return_code
            output = (result.stdout or "") + (result.stderr or "")
            (directory / f"checkpoint-{attempt}.log").write_text(output)
            recorder.record("checkpoint_result", delivery="single_editor", attempt=attempt, code=code,
                            model_calls=recorder.model_calls)
            if code == 0:
                await environment.download_file(CHECKPOINT, directory / "v1-report.json")
                recorder.record("delivery_started", delivery="shared_report", model_calls=recorder.model_calls)
                await resume(later.read_text())
                return
            if code != 1:
                raise RuntimeError(f"Public checkpoint infrastructure failed with exit code {code}")
            if attempt == 3 or recorder.model_calls >= recorder.budget:
                return
            await resume("The public first-delivery check failed. Fix and deliver again.\n\n" + output[-4000:])

    ClaudeCode.run = run
