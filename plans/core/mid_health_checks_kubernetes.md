# kubernetes health check plan

## objective

Standardize health, readiness, and startup checks for ContextUnity services on Kubernetes.

## requirements

- liveness, readiness, and startup probes per service
- dependency-aware readiness rules
- graceful shutdown behavior and probe timing

## done criteria

- every deployable service has documented probe configuration
- probe failures are observable and actionable
- rollout behavior is stable during updates
