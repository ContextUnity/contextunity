---
title: "Local TUI and user-service lifecycle"
doc_type: guide
---

# Local TUI and user-service lifecycle

## Scope and prerequisites

`contextunity tui` is a loopback-only, read-only operations client. It requires a
stored local platform-admin profile with `admin:all` and `router:introspect`.
It does not accept `CU_TOKEN`, mint a token, use remote targets, or control
services. An explicit `--endpoint` must resolve entirely to loopback addresses.

Use a valid profile name (`[A-Za-z0-9][A-Za-z0-9_.-]{0,63}`), normally `local`.
Renew a rejected profile with:

```bash
contextunity local auth login --profile local
```

## Foreground and persistent operation

Run the foreground supervisor in one terminal:

```bash
contextunity local up --profile local
```

That terminal owns foreground logs and shutdown. Attach the TUI separately:

```bash
contextunity tui --profile local
```

For the only supported background lifecycle, use the current user's systemd
manager:

```bash
contextunity local start --profile local
contextunity local status --profile local
contextunity local stop --profile local
```

`start` alone installs/reloads the exact profile unit. `status` and `stop` only
observe or stop an existing, validated matching unit. There is no root/system
manager, PID-file, process-group, remote, or arbitrary-unit fallback.

## TUI observations

The TUI renders typed service health, project introspection, bounded journal
lines, and Config information. If the foreground supervisor has no user unit,
the Logs tab reports that logs are terminal-owned. Reader or journal failures are
shown as unavailable and never change lifecycle state.

In the Logs tab, press `/` to enter a literal filter of at most 256 characters.
The filter uses only already-sanitized, bounded retained lines; applying,
clearing, or cancelling never queries the journal or changes lifecycle state.
Config output bounds, redacts, and escapes all dynamic data. Every security
configuration value displays as `[redacted]`.

Remote or privileged TUI operations, project mutation, browser control, and
non-loopback targets are deferred and unsupported in this runbook.
