# Roadmap

`trackerkit` is a unified async client for task trackers. Its goal is a clear task/project/relation contract without leaking provider SDK, concurrency, and lifecycle details into host applications.

**Last updated:** 2026-12-03 — 0.5.2 reduced GitHub metadata-update roundtrips.

Jira, Yandex Tracker, and GitHub are the maintained providers. Engineering debt and verification details live in [TECH_ROADMAP.md](TECH_ROADMAP.md).

## At a glance

Released:

- **0.3.x** — initial stabilization and provider fixes;
- **0.4.x** — GitHub Issues, canonical metadata, task writes, comments, issue deletion;
- **0.5.0** — typed configuration, safe concurrency/lifecycle, Jira Cloud search, exactness-aware counts, write results, relation batches, and capability discovery;
- **0.5.1** — structured field issues, reliable field-write readback, and explicit GitHub catalog permission failures;
- **0.5.2** — fewer redundant GitHub metadata-update reads.

| Stage | Theme | Remaining deliverables |
| --- | --- | --- |
| **Next** | Real-time sync | Webhooks, shared rate limiter, users API, richer error payloads |
| **Later** | Integration data | Custom fields, complete transition controls, bulk writes |
| **Someday** | Scale and auth | Optimized bulk relation loading, OAuth, token refresh, additional providers |

## Current status (0.5.2)

### Done

- Typed auth, provider, connection, and execution configuration with no provider fields hidden in a shared auth dictionary.
- `TrackerClient` implements the common `TaskTrackerClient` contract; the factory supports string provider IDs through the facade.
- Single-flight connection probes, TTL caching, successful-diagnostic cache population, and generation-safe invalidation.
- Serialized Jira/Yandex SDK calls, bounded GitHub HTTP concurrency, and coordinated idempotent shutdown for all providers.
- Jira Cloud enhanced search and Data Center legacy search, with Basic Cloud auth and Bearer PAT auth.
- `TaskCount` exposes Jira Cloud's approximate count explicitly; other count paths remain exact.
- `TaskWriteResult` exposes requested fields not applied by the provider and their structured `field_issues` reasons.
- GitHub field-catalog permission failures propagate with the original provider response and accepted-permissions header.
- `list_relations_many()` provides bounded reads, semantic-edge deduplication, and per-task errors.
- Relation replacement uses create-first, idempotent same-ID handling, and best-effort compensation.
- Operation-level `Capability` checks and cross-provider contract tests.
- Normalized `ConflictError`, `RateLimitError`, and `ClientClosedError`.
- Jira project updates no longer use private SDK URL/session internals; examples no longer read private facade state.

### Remaining gaps

- **Users:** models and contracts exist; all adapters raise `ProviderCapabilityError`.
- **Rate limits:** errors preserve retry metadata, but there is no shared token-bucket/RPS limiter.
- **Error payloads:** normalized types exist; structured provider payload/context is incomplete.
- **GitHub relation scale:** batching is bounded, but native reads still fan out per issue; GraphQL/bulk loading remains future work.
- **Relation replacement:** compensation is best-effort, not a provider transaction or a cross-client lock.
- **Optimistic concurrency:** Yandex SDK `If-Match` conflicts are normalized; Jira/GitHub have no common version precondition.
- **GitHub auth:** personal and OAuth user tokens are supported; installation-token discovery remains future work.

### Verification boundary

- 197 unit, facade, concurrency, and contract tests pass, including legacy Jira/Yandex payload and relation-direction regression coverage and Jira Server/Data Center search/auth coverage.
- The user confirmed the complete GitHub example after correcting repository access.
- Jira/Yandex live validation after the refactor has not been rerun. The documentation does not treat mocked coverage as proof of live provider compatibility.

## Next — real-time sync foundation

1. Add structured provider payload/context and complete `RateLimitError` coverage.
2. Add a shared configurable rate limiter with provider-specific `Retry-After` handling.
3. Implement `UserCapability` search/get-by-email/self for maintained providers.
4. Add `WebhookCapability` registration, parsing, and signature verification.
5. Add integration tests with recorded provider responses and contract coverage for new capabilities.

Host responsibilities remain webhook HTTP endpoints, OAuth redirect UI, secret storage, and bidirectional merge policy.

## Later — integration data and scale

- `Task.custom_fields` and custom-field discovery for Jira/Yandex.
- Complete Jira transition controls and provider-specific write options.
- Bulk create/update operations.
- Optimized GitHub bulk/GraphQL relation loading.
- GitHub App installation tokens and refresh support.
- Optional token-expired callbacks and `AuthProvider` composition.

## Backlog

- Common version/`if_match` support where provider APIs can enforce it.
- Logging/OpenTelemetry hooks on transports.
- Configurable retry backoff beyond current provider policies.
- Attachments.
- Yandex `delete_task` policy.
- Jira agile contracts.
- CI and pre-commit tooling.
- Recorded-response integration suites.

## Design principles

- Public relation taxonomy stays small: `relates`, `blocks`, `contains`.
- Canonical task/relation IDs are opaque and stable within a release contract.
- Unsupported operations are discoverable and raise `ProviderCapabilityError`, not raw SDK exceptions.
- Unsupported or unapplied write fields are explicit in `TaskWriteResult`; silent fallbacks are not a compatibility strategy.
- Count precision and partial batch failures are part of the result contract.
- Provider transactions are never implied for multi-step writes.
- The library does not load `.env` files or provide a synchronous facade.

## Future providers

The factory and facade accept string provider IDs. New providers still require a typed auth config and a `TaskTrackerClient` implementation. Bitrix24 and Trello remain candidates after the maintained-provider foundation; other trackers are evaluated on demand.

## Explicitly not planned

- Full provider-native relation taxonomy in the public model.
- Automatic `.env` loading inside the library.
- Provider SDK types in public return models.
- Silent fallbacks for unsupported capabilities.
- Webhook HTTP server, OAuth UI, secret vault, or bidirectional merge engine inside the library.
