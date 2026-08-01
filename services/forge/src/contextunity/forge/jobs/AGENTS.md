# Forge jobs

Read the Forge [service instructions](../../../../AGENTS.md). `jobs/` owns the
durable queue, claim/lease lifecycle, worker execution, and resumable event
projection for Forge maintenance.

- Move each job through registry, admission, claim, runner, and terminal
  recording with its revision and resource key.
- Keep Brain admission single-writer and preserve lease loss as a terminal
  lifecycle result.
- Publish bounded status and cursor-based events from the durable record.
- Add focused enqueue, claim, cancellation, lease, retry, and subscription
  tests in `services/forge/tests`.
