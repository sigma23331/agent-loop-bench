# Batch acceptance contract map

The acceptance author read `instruction.md` before implementation and did not read the Oracle. New members are invoked through `IQueue` reflection so the original library builds; absent APIs are reported as missing functionality by the running program. Existing queue, DI and event interfaces are called directly.

| Suite / case | Public contract exercised |
|---|---|
| public / running_pending_cancel | Cancellation signals running cooperative work without waiting for its body, suppresses pending work, publishes one terminal event, preserves legacy work and accurate counts |
| public / batch_shutdown | Formal `IHostedService.StopAsync` enters its drain and pauses at its public consumption-start event before the first explicit batch cancellation; host waits for an already running body, drains unrelated legacy work, allows repeated cancellation |
| public / isolation_late_finish | Another batch already has waiting work when cancellation happens; that work finishes while the cancelled batch's older body remains gated; late completion does not pollute the new work |
| hidden / invalid_operations_publish_nothing | Unknown/foreign batch rejected across all enqueue forms and cancellation; null delegates publish no work |
| hidden / waiting_all_entrypoints | All seven new enqueue forms suppress waiting bodies, DI resolution and payload broadcast; cancellation events acknowledged before return; caller-owned source remains usable |
| hidden / normal_all_entrypoints | All seven forms execute once; DI, payload, disposal, event delivery and caller-owned source survive; cancelling a settled batch adds no terminals |
| hidden / repeat_cancel_and_closed_enqueue | Concurrent/repeated cancellation is idempotent; all new entrypoints reject a cancelled batch |
| hidden / dequeued_not_started | Consumption-time cancellation, accepted-work metric accounting, and legal per-task started/completed versus unstarted/cancelled histories |
| hidden / started_listener_boundary | Started listener counts as started; reentrant cancellation supplies a signalled token rather than suppressing the body |
| hidden / ordinary_exception_priority | Ordinary exception after token cancellation remains failed and reaches existing error handler once |
| hidden / cancellation_exception_terminal | Signalled token's cancellation exception produces one cancelled terminal |
| hidden / running_noncancellable | Running noncancellable work is counted until exit and completes normally despite cancellation |
| hidden / individual_tokens_and_ownership | Individual cancellation before invocation, legacy cancelled-body invocation, batch cancellation during invocation, and caller-owned source lifetime |
| hidden / shutdown_drain_and_closed_creation | Opposite order: batch cancellation before shutdown; accepted cooperative bodies run with shutdown-signalled tokens; normal/legacy work drains; batch creation/enqueue close; existing cancellation and legacy enqueue remain usable |
| hidden / concurrent_consume_once | Overlapping consume calls do not duplicate or lose tasks; serializing consumers is also allowed |

Every case uses a fresh fixture. Gates establish observed entry, cancellation, and release; timeout bounds identify noncompletion rather than approximate race ordering. Different tasks' event sequences are not globally ordered. The consumption-time case permits another implementation to claim other tasks earlier: it asserts valid task histories and logical counts, not a particular pending-container/dequeue strategy. Consequently this finite set does not prove all dequeued-but-unclaimed schedules are correct.

Scenarios are sequential, with a 15-second per-case bound and normal stack traces. Public and hidden programs emit `{ "all_passed": bool, "cases": [{ "name": string, "passed": bool, "error": string|null }] }`, support `--output PATH` and `--scenario NAME`, and return 1 on a failed case. A timeout may leave a failed product task blocked until process exit; it is not counted as successful cancellation or shutdown.

This document maps assertions; it is not an independent approval of Oracle behavior or a claim of exhaustive lifecycle validation. Structural screening was explicitly waived by the user's subsequent instruction to continue testing Coravel.
