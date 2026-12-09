using BatchAcceptance;
using Coravel.Queuing.Broadcast;

return await ScenarioRunner.Run(args, HiddenScenarios.All());

static class HiddenScenarios
{
    public static Dictionary<string, Func<Task>> All() => new()
    {
        ["invalid_operations_publish_nothing"] = async () => { await UnknownAndForeign(); await NullDelegates(); },
        ["waiting_all_entrypoints"] = WaitingAll,
        ["normal_all_entrypoints"] = NormalAll,
        ["repeat_cancel_and_closed_enqueue"] = RepeatAndClosed,
        ["dequeued_not_started"] = DequeuedNotStarted,
        ["started_listener_boundary"] = StartedListener,
        ["ordinary_exception_priority"] = OrdinaryException,
        ["cancellation_exception_terminal"] = CancellationException,
        ["running_noncancellable"] = Noncancellable,
        ["individual_tokens_and_ownership"] = IndividualTokens,
        ["shutdown_drain_and_closed_creation"] = ShutdownDrain,
        ["concurrent_consume_once"] = ConcurrentConsume
    };

    static async Task UnknownAndForeign()
    {
        using var f = new Fixture(); using var other = new Fixture();
        foreach (var batch in new[] { Guid.NewGuid(), other.Api.Create() })
        {
            await Check.Throws<ArgumentException>(() => f.Api.Cancel(batch), "Unknown batch cancellation was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.Sync(batch, () => { }); return Task.CompletedTask; }, "Unknown batch sync enqueue was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.Async(batch, () => Task.CompletedTask); return Task.CompletedTask; }, "Unknown batch async enqueue was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.Cancellable(batch, _ => Task.CompletedTask); return Task.CompletedTask; }, "Unknown batch cancellable enqueue was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.Invocable<PlainJob>(batch); return Task.CompletedTask; }, "Unknown batch invocable was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.Payload<PayloadJob, int>(batch, 8); return Task.CompletedTask; }, "Unknown batch payload invocable was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.CancellableInvocable<CancelJob>(batch); return Task.CompletedTask; }, "Unknown batch cancellable invocable was accepted");
            await Check.Throws<ArgumentException>(() => { f.Api.Broadcast(batch, new PayloadEvent()); return Task.CompletedTask; }, "Unknown batch broadcast was accepted");
        }
        Check.Zero(f);
    }

    static async Task NullDelegates()
    {
        using var f = new Fixture(); var batch = f.Api.Create();
        await Check.Throws<ArgumentNullException>(() => { f.Api.Sync(batch, null!); return Task.CompletedTask; }, "Null Action accepted");
        await Check.Throws<ArgumentNullException>(() => { f.Api.Async(batch, null!); return Task.CompletedTask; }, "Null async delegate accepted");
        await Check.Throws<ArgumentNullException>(() => { f.Api.Cancellable(batch, null!); return Task.CompletedTask; }, "Null token delegate accepted");
        Check.Zero(f);
        await Check.Done(f.Consume());
        Check.That(f.Seen.Events.IsEmpty, "Invalid delegate validation published task events");
    }

    static async Task WaitingAll()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); int bodies = 0, payloadEvents = 0;
        f.Seen.OnEvent = item => { if (item is PayloadEvent) payloadEvents++; return Task.CompletedTask; };
        var ids = new List<Guid>
        {
            f.Api.Sync(batch, () => bodies++),
            f.Api.Async(batch, () => { bodies++; return Task.CompletedTask; }),
            f.Api.Cancellable(batch, _ => { bodies++; return Task.CompletedTask; }),
            f.Api.Invocable<PlainJob>(batch),
            f.Api.Payload<PayloadJob, int>(batch, 87)
        };
        var (id, source) = f.Api.CancellableInvocable<CancelJob>(batch); ids.Add(id);
        using (source)
        {
            f.Api.Broadcast(batch, new PayloadEvent());
            Check.That(f.Queue.GetMetrics().WaitingCount() == 7, "Batch entrypoints did not publish seven waiting tasks");
            await Check.Done(f.Api.Cancel(batch));
            Check.Zero(f);
            foreach (var task in ids) f.Seen.Terminal(task, "QueueTaskCancelled", false);
            Check.That(f.Seen.Events.Count(e => e.Kind == "QueueTaskCancelled") == 7, "Waiting broadcast did not get one cancellation terminal");
            source.Cancel();
            await Check.Done(f.Consume());
            Check.That(bodies == 0 && payloadEvents == 0 && f.Jobs.Created == 0,
                "Suppressed waiting task invoked a body, resolved DI, or broadcast its payload");
            Check.That(f.Seen.Events.Count(e => e.Kind == "QueueTaskCancelled") == 7, "Draining suppressed work repeated cancellation events");
            Check.Zero(f);
        }
    }

    static async Task NormalAll()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); int bodies = 0, payloadEvents = 0;
        f.Seen.OnEvent = item => { if (item is PayloadEvent) payloadEvents++; return Task.CompletedTask; };
        var ids = new List<Guid>
        {
            f.Api.Sync(batch, () => Interlocked.Increment(ref bodies)),
            f.Api.Async(batch, () => { Interlocked.Increment(ref bodies); return Task.CompletedTask; }),
            f.Api.Cancellable(batch, token => { Check.That(!token.IsCancellationRequested, "Fresh batch token already cancelled"); Interlocked.Increment(ref bodies); return Task.CompletedTask; }),
            f.Api.Invocable<PlainJob>(batch),
            f.Api.Payload<PayloadJob, int>(batch, 932)
        };
        var (id, source) = f.Api.CancellableInvocable<CancelJob>(batch); ids.Add(id);
        using (source)
        {
            f.Api.Broadcast(batch, new PayloadEvent());
            await Check.Done(f.Consume());
            Check.That(bodies == 3 && payloadEvents == 1, "Batch delegate or broadcast did not execute once");
            Check.That(f.Jobs.Created == 3 && f.Jobs.Invoked == 3 && f.Jobs.Disposed == 3 && f.Jobs.Payload == 932,
                "Batch invocable lost DI scope disposal or payload delivery");
            foreach (var task in ids) f.Seen.Terminal(task, "QueueTaskCompleted", true);
            Check.That(f.Seen.Events.Count(e => e.Kind == "QueueTaskCompleted") == 7, "Successful broadcast lacks exactly one completion");
            source.Cancel(); // The caller still owns this source after execution.
            await Check.Done(f.Api.Cancel(batch));
            Check.That(f.Seen.Events.Count(e => e.Kind == "QueueTaskCancelled") == 0, "Cancelling settled batch duplicated terminal events");
            Check.Zero(f);
        }
    }

    static async Task RepeatAndClosed()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); int executed = 0;
        var id = f.Api.Sync(batch, () => executed++);
        await Check.Done(Task.WhenAll(f.Api.Cancel(batch), f.Api.Cancel(batch)));
        await Check.Done(f.Api.Cancel(batch));
        await Check.Throws<InvalidOperationException>(() => { f.Api.Sync(batch, () => { }); return Task.CompletedTask; }, "Cancelled batch accepted sync work");
        await Check.Throws<InvalidOperationException>(() => { f.Api.Async(batch, () => Task.CompletedTask); return Task.CompletedTask; }, "Cancelled batch accepted async work");
        await Check.Throws<InvalidOperationException>(() => { f.Api.Cancellable(batch, _ => Task.CompletedTask); return Task.CompletedTask; }, "Cancelled batch accepted token work");
        await Check.Throws<InvalidOperationException>(() => { f.Api.Invocable<PlainJob>(batch); return Task.CompletedTask; }, "Cancelled batch accepted invocable");
        await Check.Throws<InvalidOperationException>(() => { f.Api.Payload<PayloadJob, int>(batch, 9); return Task.CompletedTask; }, "Cancelled batch accepted payload");
        await Check.Throws<InvalidOperationException>(() => { f.Api.CancellableInvocable<CancelJob>(batch); return Task.CompletedTask; }, "Cancelled batch accepted cancellable invocable");
        await Check.Throws<InvalidOperationException>(() => { f.Api.Broadcast(batch, new PayloadEvent()); return Task.CompletedTask; }, "Cancelled batch accepted broadcast");
        await Check.Done(f.Consume());
        Check.That(executed == 0, "Repeated cancellation let work execute");
        f.Seen.Terminal(id, "QueueTaskCancelled", false); Check.Zero(f);
    }

    static async Task DequeuedNotStarted()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); int bodies = 0; bool checkedBoundary = false;
        var release = new Gate();
        var first = f.Queue.QueueTask(() => { });
        var a = f.Api.Async(batch, async () => { Interlocked.Increment(ref bodies); await release.Task; });
        var b = f.Api.Async(batch, async () => { Interlocked.Increment(ref bodies); await release.Task; });
        f.Seen.OnEvent = item =>
        {
            if (item is QueueTaskStarted started && started.Guid == first)
            {
                checkedBoundary = true;
                var metrics = f.Queue.GetMetrics();
                Check.That(metrics.WaitingCount() >= 0 && metrics.RunningCount() >= 1 &&
                    metrics.WaitingCount() + metrics.RunningCount() == 3,
                    "Accepted work disappeared from waiting/running metrics before any task could settle");
                f.Api.Cancel(batch).GetAwaiter().GetResult();
                Check.That(f.Queue.GetMetrics().WaitingCount() == 0, "Cancellation acknowledged before dequeued waiting work was removed logically");
                release.Open();
            }
            return Task.CompletedTask;
        };
        await Check.Done(f.Consume());
        Check.That(checkedBoundary, "Consumption did not publish the legacy start observation");
        int started = 0;
        foreach (var id in new[] { a, b })
        {
            bool claimed = f.Seen.Count("QueueTaskStarted", id) != 0;
            if (claimed) started++;
            f.Seen.Terminal(id, claimed ? "QueueTaskCompleted" : "QueueTaskCancelled", claimed);
        }
        Check.That(bodies == started, "Task body execution disagreed with its start/terminal history");
        f.Seen.Terminal(first, "QueueTaskCompleted", true); Check.Zero(f);
    }

    static async Task StartedListener()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); bool entered = false, signalled = false;
        var id = f.Api.Cancellable(batch, token => { entered = true; signalled = token.IsCancellationRequested; return Task.CompletedTask; });
        f.Seen.OnEvent = item =>
        {
            if (item is QueueTaskStarted started && started.Guid == id)
            {
                f.Api.Cancel(batch).GetAwaiter().GetResult();
                Check.That(f.Queue.GetMetrics().RunningCount() == 1 && f.Queue.GetMetrics().WaitingCount() == 0,
                    "Started listener boundary was not counted as running");
            }
            return Task.CompletedTask;
        };
        await Check.Done(f.Consume());
        Check.That(entered && signalled, "Started listener cancellation suppressed an already-started body or failed to signal its token");
        f.Seen.Terminal(id, "QueueTaskCancelled", true); Check.Zero(f);
    }

    static async Task OrdinaryException()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); var entered = new Gate(); var release = new Gate();
        int errors = 0;
        f.Queue.OnError(error => { if (error is InvalidOperationException) Interlocked.Increment(ref errors); });
        var id = f.Api.Cancellable(batch, async _ => { entered.Open(); await release.Task; throw new InvalidOperationException("ordinary task failure"); });
        var consume = f.Consume(); await Check.Done(entered.Task);
        try { await Check.Done(f.Api.Cancel(batch)); }
        finally { release.Open(); }
        await Check.Done(consume);
        Check.That(errors == 1, "Ordinary task failure after cancellation did not reach the error handler exactly once");
        f.Seen.Terminal(id, "DequeuedTaskFailed", true); Check.Zero(f);
    }

    static async Task CancellationException()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); var entered = new Gate(); var release = new Gate();
        var id = f.Api.Cancellable(batch, async token => { entered.Open(); await release.Task; token.ThrowIfCancellationRequested(); });
        var consume = f.Consume(); await Check.Done(entered.Task);
        try { await Check.Done(f.Api.Cancel(batch)); }
        finally { release.Open(); }
        await Check.Done(consume);
        f.Seen.Terminal(id, "QueueTaskCancelled", true); Check.Zero(f);
    }

    static async Task Noncancellable()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); var entered = new Gate(); var release = new Gate();
        int bodies = 0;
        var id = f.Api.Async(batch, async () => { entered.Open(); await release.Task; bodies++; });
        var consume = f.Consume(); await Check.Done(entered.Task);
        try
        {
            await Check.Done(f.Api.Cancel(batch));
            Check.That(f.Queue.GetMetrics().RunningCount() == 1, "Cancellation prematurely removed running noncancellable work");
            Check.That(f.Seen.Count("QueueTaskCancelled", id) == 0, "Running noncancellable work was classified cancelled");
        }
        finally { release.Open(); }
        await Check.Done(consume);
        Check.That(bodies == 1, "Running noncancellable work did not finish");
        f.Seen.Terminal(id, "QueueTaskCompleted", true); Check.Zero(f);
    }

    static async Task IndividualTokens()
    {
        using (var f = new Fixture())
        {
            var batch = f.Api.Create();
            var (id, source) = f.Api.CancellableInvocable<CancelJob>(batch);
            using (source)
            {
                source.Cancel();
                await Check.Done(f.Consume());
                Check.That(f.Jobs.Invoked == 1 && f.Jobs.SawCancellation, "Individual cancellation suppressed a batch invocable instead of supplying its token");
                f.Seen.Terminal(id, "QueueTaskCancelled", true);
                await Check.Done(f.Api.Cancel(batch));
                source.Cancel(); Check.Zero(f);
            }
        }
        using (var f = new Fixture())
        {
            var (id, source) = f.Queue.QueueCancellableInvocable<CancelJob>();
            source.Cancel();
            await Check.Done(f.Consume());
            Check.That(f.Jobs.Invoked == 1 && f.Jobs.SawCancellation, "Legacy individual cancellation stopped invoking its body");
            f.Seen.Terminal(id, "QueueTaskCompleted", true); Check.Zero(f);
        }
        using (var f = new Fixture())
        {
            f.Jobs.Block = true; var batch = f.Api.Create();
            var (id, source) = f.Api.CancellableInvocable<CancelJob>(batch);
            using (source)
            {
                var consume = f.Consume(); await Check.Done(f.Jobs.Entered.Task);
                try
                {
                    await Check.Done(f.Api.Cancel(batch));
                    source.Cancel();
                    Check.That(source.IsCancellationRequested, "Batch cancellation did not signal individually cancellable invocable");
                }
                finally { f.Jobs.Release.Open(); }
                await Check.Done(consume);
                source.Cancel();
                Check.That(f.Jobs.SawCancellation, "Running invocable did not observe batch cancellation");
                f.Seen.Terminal(id, "QueueTaskCancelled", true); Check.Zero(f);
            }
        }
    }

    static async Task ShutdownDrain()
    {
        // Retain the opposite order: explicit batch cancellation before shutdown.
        using (var before = new Fixture(hosted: true))
        {
            var batchBefore = before.Api.Create(); var entered = new Gate(); var release = new Gate();
            int pendingRuns = 0, legacyRuns = 0;
            var running = before.Api.Cancellable(batchBefore, async _ => { entered.Open(); await release.Task; });
            var consume = before.Consume(); await Check.Done(entered.Task);
            var pending = before.Api.Sync(batchBefore, () => pendingRuns++);
            var legacyBefore = before.Queue.QueueTask(() => legacyRuns++);
            try
            {
                await Check.Done(before.Api.Cancel(batchBefore));
                var stop = before.Stop();
                release.Open();
                await Check.Done(Task.WhenAll(consume, stop));
            }
            finally { release.Open(); }
            Check.That(pendingRuns == 0 && legacyRuns == 1, "Cancellation before shutdown changed suppression or legacy drain");
            before.Seen.Terminal(running, "QueueTaskCancelled", true);
            before.Seen.Terminal(pending, "QueueTaskCancelled", false);
            before.Seen.Terminal(legacyBefore, "QueueTaskCompleted", true);
            Check.Zero(before);
        }
        using var f = new Fixture(hosted: true); var batch = f.Api.Create(); bool tokenWasCancelled = false;
        int normal = 0;
        var a = f.Api.Cancellable(batch, token => { tokenWasCancelled = token.IsCancellationRequested; return Task.CompletedTask; });
        var b = f.Api.Sync(batch, () => normal++);
        var (legacy, _) = f.Queue.QueueCancellableInvocable<CancelJob>();
        await Check.Done(f.Stop());
        Check.That(tokenWasCancelled && normal == 1 && f.Jobs.Invoked == 1 && f.Jobs.SawCancellation,
            "Shutdown did not drain accepted batch and legacy work with signalled cooperative tokens");
        f.Seen.Terminal(a, "QueueTaskCancelled", true);
        f.Seen.Terminal(b, "QueueTaskCompleted", true);
        f.Seen.Terminal(legacy, "QueueTaskCompleted", true);
        await Check.Throws<InvalidOperationException>(() => { f.Api.Create(); return Task.CompletedTask; }, "Shutdown allowed batch creation");
        await Check.Throws<InvalidOperationException>(() => { f.Api.Sync(batch, () => { }); return Task.CompletedTask; }, "Shutdown allowed new batch work");
        await Check.Done(f.Api.Cancel(batch));
        var old = f.Queue.QueueTask(() => normal++);
        await Check.Done(f.Consume());
        Check.That(normal == 2, "Shutdown changed legacy enqueue behavior");
        f.Seen.Terminal(old, "QueueTaskCompleted", true); Check.Zero(f);
    }

    static async Task ConcurrentConsume()
    {
        using var f = new Fixture(); var batch = f.Api.Create(); var entered = new Gate(); var release = new Gate();
        int invocations = 0;
        var a = f.Api.Async(batch, async () => { Interlocked.Increment(ref invocations); entered.Open(); await release.Task; });
        var consume1 = f.Consume(); await Check.Done(entered.Task);
        var b = f.Api.Sync(batch, () => Interlocked.Increment(ref invocations));
        var consume2 = Task.Run(f.Consume);
        release.Open();
        await Check.Done(Task.WhenAll(consume1, consume2));
        Check.That(invocations == 2, "Concurrent consumers duplicated or lost a task");
        f.Seen.Terminal(a, "QueueTaskCompleted", true); f.Seen.Terminal(b, "QueueTaskCompleted", true); Check.Zero(f);
    }
}
