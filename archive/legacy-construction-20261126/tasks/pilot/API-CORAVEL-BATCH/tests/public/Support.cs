using System.Collections.Concurrent;
using System.Reflection;
using System.Runtime.ExceptionServices;
using System.Text.Json;
using Coravel;
using Coravel.Events.Interfaces;
using Coravel.Invocable;
using Coravel.Queuing;
using Coravel.Queuing.Interfaces;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using ProductQueue = Coravel.Queuing.Queue;

namespace BatchAcceptance;

public static class Check
{
    public static void That(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    public static async Task Throws<T>(Func<Task> action, string message) where T : Exception
    {
        try { await action(); }
        catch (T) { return; }
        throw new Exception(message);
    }

    public static Task Done(Task task) => task.WaitAsync(TimeSpan.FromSeconds(6));
    public static void Zero(Fixture f)
    {
        var m = f.Queue.GetMetrics();
        That(m.WaitingCount() == 0 && m.RunningCount() == 0,
            $"Settled work must leave zero waiting/running, got {m.WaitingCount()}/{m.RunningCount()}");
    }
}

public sealed class Gate
{
    private readonly TaskCompletionSource<bool> _source = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public Task Task => _source.Task;
    public void Open() => _source.TrySetResult(true);
}

public sealed class Observation : IDispatcher
{
    public readonly ConcurrentQueue<(string Kind, Guid Id)> Events = new();
    public Func<IEvent, Task>? OnEvent;
    public async Task Broadcast<TEvent>(TEvent item) where TEvent : IEvent
    {
        object boxed = item!;
        string kind = boxed.GetType().Name;
        var prop = boxed.GetType().GetProperty(kind == "QueueTaskCancelled" ? "TaskGuid" : "Guid");
        if (prop?.GetValue(boxed) is Guid id) Events.Enqueue((kind, id));
        if (OnEvent != null) await OnEvent(item);
    }

    public int Count(string kind, Guid id) => Events.Count(e => e.Kind == kind && e.Id == id);
    public void Terminal(Guid id, string expected, bool started)
    {
        var terminals = Events.Where(e => e.Id == id && e.Kind is "QueueTaskCompleted" or "DequeuedTaskFailed" or "QueueTaskCancelled").ToArray();
        Check.That(terminals.Length == 1 && terminals[0].Kind == expected,
            $"Task {id} must emit exactly one {expected} terminal; got {string.Join(',', terminals.Select(e => e.Kind))}");
        Check.That(Count("QueueTaskStarted", id) == (started ? 1 : 0),
            $"Task {id} has an incorrect started-event count");
    }
}

// Only the proposed API is reflected, so the unchanged baseline still builds.
public sealed class BatchApi
{
    private readonly IQueue _queue;
    public BatchApi(IQueue queue)
    {
        _queue = queue;
        var cancelled = typeof(IQueue).Assembly.GetType("Coravel.Queuing.Broadcast.QueueTaskCancelled");
        Check.That(cancelled != null && typeof(IEvent).IsAssignableFrom(cancelled) &&
            cancelled.GetProperty("TaskGuid")?.PropertyType == typeof(Guid),
            "Missing batch functionality: QueueTaskCancelled with Guid TaskGuid");
    }

    private object? Call(string name, Type[] parameters, object?[] args, Type[]? generics = null)
    {
        var candidates = typeof(IQueue).GetMethods().Where(m => m.Name == name &&
            m.GetGenericArguments().Length == (generics?.Length ?? 0));
        MethodInfo? found = null;
        foreach (var candidate in candidates)
        {
            var method = generics == null ? candidate : candidate.MakeGenericMethod(generics);
            if (method.GetParameters().Select(p => p.ParameterType).SequenceEqual(parameters)) { found = method; break; }
        }
        Check.That(found != null, $"Missing batch functionality: IQueue.{name}({string.Join(',', parameters.Select(t => t.Name))})");
        try { return found!.Invoke(_queue, args); }
        catch (TargetInvocationException e) when (e.InnerException != null)
        {
            ExceptionDispatchInfo.Capture(e.InnerException).Throw();
            throw;
        }
    }

    public Guid Create() => (Guid)Call("CreateBatch", Type.EmptyTypes, [])!;
    public Task Cancel(Guid batch) => (Task)Call("CancelBatchAsync", [typeof(Guid)], [batch])!;
    public Guid Sync(Guid batch, Action action) => (Guid)Call("QueueTask", [typeof(Guid), typeof(Action)], [batch, action])!;
    public Guid Async(Guid batch, Func<Task> action) => (Guid)Call("QueueAsyncTask", [typeof(Guid), typeof(Func<Task>)], [batch, action])!;
    public Guid Cancellable(Guid batch, Func<CancellationToken, Task> action) => (Guid)Call("QueueAsyncTask", [typeof(Guid), typeof(Func<CancellationToken, Task>)], [batch, action])!;
    public Guid Invocable<T>(Guid batch) where T : IInvocable => (Guid)Call("QueueInvocable", [typeof(Guid)], [batch], [typeof(T)])!;
    public Guid Payload<T, P>(Guid batch, P payload) where T : IInvocable, IInvocableWithPayload<P> =>
        (Guid)Call("QueueInvocableWithPayload", [typeof(Guid), typeof(P)], [batch, payload], [typeof(T), typeof(P)])!;
    public (Guid, CancellationTokenSource) CancellableInvocable<T>(Guid batch) where T : IInvocable, ICancellableTask =>
        ((Guid, CancellationTokenSource))Call("QueueCancellableInvocable", [typeof(Guid)], [batch], [typeof(T)])!;
    public void Broadcast<T>(Guid batch, T payload) where T : IEvent =>
        Call("QueueBroadcast", [typeof(Guid), typeof(T)], [batch, payload], [typeof(T)]);
}

public sealed class JobState
{
    public int Created, Invoked, Disposed;
    public int Payload;
    public bool SawCancellation;
    public bool Block;
    public readonly Gate Entered = new(), Release = new();
}

public sealed class PlainJob : IInvocable, IDisposable
{
    private readonly JobState _state;
    public PlainJob(JobState state) { _state = state; Interlocked.Increment(ref state.Created); }
    public Task Invoke() { Interlocked.Increment(ref _state.Invoked); return Task.CompletedTask; }
    public void Dispose() => Interlocked.Increment(ref _state.Disposed);
}

public sealed class PayloadJob : IInvocable, IInvocableWithPayload<int>, IDisposable
{
    private readonly JobState _state;
    public int Payload { get; set; }
    public PayloadJob(JobState state) { _state = state; Interlocked.Increment(ref state.Created); }
    public Task Invoke() { Interlocked.Increment(ref _state.Invoked); _state.Payload = Payload; return Task.CompletedTask; }
    public void Dispose() => Interlocked.Increment(ref _state.Disposed);
}

public sealed class CancelJob : IInvocable, ICancellableTask, IDisposable
{
    private readonly JobState _state;
    public CancellationToken Token { get; set; }
    public CancelJob(JobState state) { _state = state; Interlocked.Increment(ref state.Created); }
    public async Task Invoke()
    {
        Interlocked.Increment(ref _state.Invoked);
        _state.Entered.Open();
        if (_state.Block) await _state.Release.Task;
        _state.SawCancellation = Token.IsCancellationRequested;
    }
    public void Dispose() => Interlocked.Increment(ref _state.Disposed);
}

public sealed class PayloadEvent : IEvent { }

public sealed class Fixture : IDisposable
{
    public ServiceProvider Provider { get; }
    public ProductQueue Queue { get; }
    public Observation Seen { get; } = new();
    public JobState Jobs { get; } = new();
    public BatchApi Api { get; }
    public Fixture(bool hosted = false)
    {
        var services = new ServiceCollection();
        services.AddLogging();
        services.AddSingleton<IConfiguration>(new ConfigurationBuilder().Build());
        services.AddSingleton<IDispatcher>(Seen);
        services.AddSingleton(Jobs);
        services.AddTransient<PlainJob>();
        services.AddTransient<PayloadJob>();
        services.AddTransient<CancelJob>();
        if (hosted) services.AddQueue();
        Provider = services.BuildServiceProvider();
        Queue = hosted ? (ProductQueue)Provider.GetRequiredService<IQueue>() :
            new ProductQueue(Provider.GetRequiredService<IServiceScopeFactory>(), Seen);
        Api = new BatchApi(Queue);
    }
    public Task Consume() => Queue.ConsumeQueueAsync();
    public Task Stop() => Provider.GetRequiredService<IEnumerable<IHostedService>>().Single().StopAsync(CancellationToken.None);
    public void Dispose() { Jobs.Release.Open(); Provider.Dispose(); }
}

public static class PublicScenarios
{
    public static async Task RunningAndPending()
    {
        using var f = new Fixture();
        var batch = f.Api.Create();
        var entered = new Gate(); var release = new Gate();
        CancellationToken supplied = default;
        int pending = 0, legacy = 0;
        var running = f.Api.Cancellable(batch, async token => { supplied = token; entered.Open(); await release.Task; });
        var consume = f.Consume();
        await Check.Done(entered.Task);
        var waiting = f.Api.Sync(batch, () => Interlocked.Increment(ref pending));
        var old = f.Queue.QueueTask(() => Interlocked.Increment(ref legacy));
        try
        {
            await Check.Done(f.Api.Cancel(batch));
            Check.That(supplied.IsCancellationRequested, "Running task did not receive batch cancellation");
            Check.That(f.Queue.GetMetrics().RunningCount() == 1 && f.Queue.GetMetrics().WaitingCount() == 1,
                "Cancellation acknowledged with incorrect waiting/running metrics");
            f.Seen.Terminal(waiting, "QueueTaskCancelled", false);
            Check.That(f.Seen.Count("QueueTaskCancelled", running) == 0, "Running work became terminal before its body exited");
        }
        finally { release.Open(); }
        await Check.Done(consume);
        await Check.Done(f.Consume());
        Check.That(pending == 0 && legacy == 1, "Cancelled pending work ran or unrelated legacy work was lost");
        f.Seen.Terminal(running, "QueueTaskCancelled", true);
        f.Seen.Terminal(old, "QueueTaskCompleted", true);
        Check.Zero(f);
    }

    public static async Task BatchAndShutdown()
    {
        using var f = new Fixture(hosted: true);
        var batch = f.Api.Create();
        var entered = new Gate(); var cancelled = new Gate(); var release = new Gate();
        var drainEntered = new Gate(); var drainRelease = new Gate(); var legacyRan = new Gate();
        int consumptionStarts = 0;
        f.Seen.OnEvent = async item =>
        {
            if (item is Coravel.Queuing.Broadcast.QueueConsumationStarted &&
                Interlocked.Increment(ref consumptionStarts) == 2)
            {
                drainEntered.Open();
                await drainRelease.Task;
            }
        };
        int suppressed = 0, legacy = 0;
        var id = f.Api.Cancellable(batch, async token =>
        {
            using var registration = token.Register(cancelled.Open);
            entered.Open(); await release.Task;
        });
        var consume = f.Consume();
        await Check.Done(entered.Task);
        var waiting = f.Api.Sync(batch, () => suppressed++);
        var old = f.Queue.QueueTask(() => { legacy++; legacyRan.Open(); });
        var stop = f.Stop();
        try
        {
            await Check.Done(drainEntered.Task);
            // The first batch cancellation occurs after shutdown has entered its drain.
            await Check.Done(f.Api.Cancel(batch));
            await Check.Done(cancelled.Task);
            f.Seen.Terminal(waiting, "QueueTaskCancelled", false);
            drainRelease.Open();
            await Check.Done(legacyRan.Task);
            Check.That(!stop.IsCompleted, "Hosted shutdown returned while an accepted body was still running");
            await Check.Done(f.Api.Cancel(batch));
        }
        finally { drainRelease.Open(); release.Open(); }
        await Check.Done(Task.WhenAll(stop, consume));
        Check.That(suppressed == 0 && legacy == 1, "Shutdown lost unrelated work or executed suppressed work");
        f.Seen.Terminal(id, "QueueTaskCancelled", true);
        f.Seen.Terminal(waiting, "QueueTaskCancelled", false);
        f.Seen.Terminal(old, "QueueTaskCompleted", true);
        Check.Zero(f);
    }

    public static async Task IsolationAndLateFinish()
    {
        using var f = new Fixture();
        var first = f.Api.Create(); var second = f.Api.Create();
        Check.That(first != second, "Batch identities are not distinct");
        var entered = new Gate(); var release = new Gate();
        int other = 0;
        var old = f.Api.Cancellable(first, async _ => { entered.Open(); await release.Task; });
        var consume = f.Consume();
        await Check.Done(entered.Task);
        var newer = f.Api.Sync(second, () => other++);
        try
        {
            await Check.Done(f.Api.Cancel(first));
            await Check.Done(f.Consume());
            Check.That(other == 1 && f.Queue.GetMetrics().RunningCount() == 1, "Unrelated batch did not complete independently");
            f.Seen.Terminal(newer, "QueueTaskCompleted", true);
        }
        finally { release.Open(); }
        await Check.Done(consume);
        await Check.Done(f.Api.Cancel(first));
        f.Seen.Terminal(old, "QueueTaskCancelled", true);
        Check.Zero(f);
    }

    public static Dictionary<string, Func<Task>> All() => new()
    {
        ["running_pending_cancel"] = RunningAndPending,
        ["batch_shutdown"] = BatchAndShutdown,
        ["isolation_late_finish"] = IsolationAndLateFinish
    };
}

public static class ScenarioRunner
{
    public static async Task<int> Run(string[] args, Dictionary<string, Func<Task>> scenarios)
    {
        string selection = "all"; string? output = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] == "--scenario" && i + 1 < args.Length) selection = args[++i];
            else if (args[i] == "--output" && i + 1 < args.Length) output = args[++i];
        }
        if (selection != "all" && !scenarios.ContainsKey(selection))
        {
            Console.WriteLine(JsonSerializer.Serialize(new { error = "Unknown scenario", scenario = selection }));
            return 2;
        }
        var results = new List<object>(); int failed = 0;
        foreach (var (name, scenario) in scenarios)
        {
            if (selection != "all" && name != selection) continue;
            try
            {
                await Task.Run(scenario).WaitAsync(TimeSpan.FromSeconds(15));
                results.Add(new { name, passed = true, error = (string?)null });
            }
            catch (Exception e)
            {
                failed++;
                results.Add(new { name, passed = false, error = e.ToString() });
            }
        }
        string json = JsonSerializer.Serialize(new { all_passed = failed == 0, cases = results });
        Console.WriteLine(json);
        if (output != null)
        {
            string? directory = Path.GetDirectoryName(output);
            if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);
            File.WriteAllText(output, json + Environment.NewLine);
        }
        return failed == 0 ? 0 : 1;
    }
}
