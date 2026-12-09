# Goal

Extend Coravel's existing in-memory queue with explicit batches that can be cancelled without losing compatibility with its current queue API. A batch owns queued work, not a transaction over arbitrary business side effects. Implement the behavior in the Coravel product library. Preserve the complete repository, existing public APIs, native tests, event broadcasting, dependency-injection scopes, error handling and hosted queue shutdown. Do not implement an alternative queue in the test runner or a sample application. Standard .NET collections and synchronization primitives are allowed; no persistence, retries or external service is required.

# External contract

Add these members to `Coravel.Queuing.Interfaces.IQueue` and its implementation. Existing overloads remain available:

- `Guid CreateBatch()` creates a distinct open batch belonging to this queue instance.
- `Guid QueueTask(Guid batchId, Action workItem)` and `Guid QueueAsyncTask(Guid batchId, Func<Task> asyncItem)` enqueue non-cancellable work.
- `Guid QueueAsyncTask(Guid batchId, Func<CancellationToken, Task> asyncItem)` enqueues cooperatively cancellable work and supplies its token when invoked.
- `Guid QueueInvocable<T>(Guid batchId) where T : IInvocable` and `Guid QueueInvocableWithPayload<T, TParams>(Guid batchId, TParams payload) where T : IInvocable, IInvocableWithPayload<TParams>` preserve DI resolution and payload delivery.
- `(Guid, CancellationTokenSource) QueueCancellableInvocable<T>(Guid batchId) where T : IInvocable, ICancellableTask` retains individual cancellation as well as batch cancellation.
- `void QueueBroadcast<TEvent>(Guid batchId, TEvent toBroadcast) where TEvent : IEvent` enqueues the usual event broadcast.
- `Task CancelBatchAsync(Guid batchId)` cancels that batch. An unknown batch, including a handle from another queue instance, raises `ArgumentException` on batch operations. Enqueueing into a cancelled batch raises `InvalidOperationException`. Null work delegates raise `ArgumentNullException` without publishing work. Repeated cancellation succeeds idempotently.

Batch enqueue, cancellation and task-start decisions must have a consistent order. Operations that overlap may take either legal order; an enqueue that has returned before cancellation starts belongs to that cancellation. When cancellation completes, all still-waiting work of that batch has been prevented from starting, its cancelled terminal events have been dispatched, and cancellation has been requested on all its running cancellable work. Cancellation must not wait for running task bodies to finish. It does not affect other batches or legacy work.

A task becomes started when the queue claims it for execution, immediately before broadcasting `QueueTaskStarted`. Thus a task whose started listener is already running counts as started, even if its body has not yet been called. All started tasks retain that event. A waiting task cancelled by its batch emits no started event and never invokes its body, resolves an invocable or broadcasts its payload event. This also applies to work removed from the pending collection by a consume operation but not yet claimed as started.

Add `Coravel.Queuing.Broadcast.QueueTaskCancelled : IEvent` with public `Guid TaskGuid { get; }`. Each batch task produces exactly one terminal event: completed, failed, or cancelled. Waiting work suppressed by batch cancellation is cancelled. For started cancellable batch work, a normal return after its token was cancelled, or an `OperationCanceledException` while its supplied token is cancelled, is cancelled. An ordinary exception takes priority and remains failed, invoking the existing error handler. A started non-cancellable task continues and completes or fails normally despite batch cancellation. Cancellation never rolls back side effects. A terminal task cannot later acquire another terminal event.

Metrics must count logically waiting and running work, including dequeued work not yet started. Suppressed waiting work ceases to count before cancellation acknowledges; running work remains counted until execution exits. Completed operations must leave nonnegative, accurate counts; after all work settles both counts are zero. Events for different tasks may interleave freely. Do not hold state synchronization while invoking user delegates, cancellation callbacks or event listeners. Concurrent consume calls must not execute any task twice. An independent consume call can drain newly queued work while an earlier consume awaits a running async body; do not serialize those calls behind body completion.

# Compatibility constraints

Legacy individual cancellation still invokes the invocable with its cancelled token; it must not silently adopt the new waiting-task suppression rule. Legacy terminal-event and error behavior remain unchanged. For batch cancellable invocables, the caller owns the returned token source's disposal; the queue must not dispose it, so `Cancel()` remains usable after batch cancellation. Tokens internally created for delegate work may be disposed after execution settles.

`ConsumeQueueOnShutdown` closes creation of batches and new batch enqueue operations with `InvalidOperationException`, requests cancellation through the existing lifecycle, and drains accepted work. Cancelling an existing batch during or after shutdown remains permitted. Batch work not explicitly batch-cancelled retains shutdown drain behavior: cancellable bodies are invoked with signalled tokens. Already running consumption must finish before the existing hosted service exits. Legacy enqueue behavior remains unchanged. Callbacks/listeners used by the acceptance tests complete normally; no total ordering between independent listeners is required.

Run the existing native tests and the public scenarios with `bash public-tests/run.sh`. Public scenarios are new functionality tests, so their baseline missing-feature failures are expected. Do not edit supplied test assertions or resources. Deliver the product implementation; test-only or fixture changes do not satisfy the contract.
