# Implementation responsibility manifest

- job-tracker (server.py): HTTP routes, independent subscribers, SSE framing, collector driver and transaction boundary; starts the acquisition worker.
- domain.py: validation, XML projection, counter folding, attempt/timing/sampling, DAG cycle/topological/critical-path algorithms.
- history.py: Avro-Json event matching, idempotent record assembly, retry attempt grouping and counter compilation.
- store.py: source receipts/precedence, persistent canonical jobs/versions, leases/ack receipts, frozen snapshots, event IDs/floor.
- transport.py: generic HTTP transport and redirect policy; imports no tracker/domain modules.
- upstream.py: own HTTP wire requests, no-redirect/standby handling, live response projection, distinct archive conversion.
- collector.py: own independently progressing live/history stages/checkpoints/queues and retry deadlines, fair scheduling, UTC history discovery, shared-source commits, raw cache eviction/reload, archive lookup/listing and kill forwarding/recovery.
- job-notifier (notifier.py): independent SSE HTTP client, own frame parsing, cursor/phase/outbox persistence, reconnect and webhook retry.
- webui.py: self-contained browser assets, fetch/SSE integration and safe DOM text rendering.

Runtime dependencies are Python 3.12 standard library only. urllib/http.server provide transport; json/XML parse syntax; sqlite3 provides storage and atomic transactions; threading provides scheduling primitives; hashlib/hmac provide digest/signature primitives. No domain workflow, tracker, Hadoop/S3 SDK, durable queue or outbox package is used. Both persistent schemas and all domain transitions/recovery decisions are implemented here. No simulator storage is read. The notifier connects via HTTP rather than importing Store/Collectors. It shares only the generic transport module with the tracker, never the tracker database or its domain state.
