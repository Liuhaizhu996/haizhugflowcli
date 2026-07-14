# Predict: Haizhu GFlow Studio embedded GUI

## Verdict: CAUTION

**Confidence:** 8/10

## Summary

The existing FastAPI daemon, SQLite queue, and `FlowWorker` are the correct reuse
points for an embedded web GUI. A packaged, zero-build SPA keeps the Python
distribution coherent and is simpler than the older unimplemented Tauri/React
proposal, but authentication, browser-profile ownership, and container deployment
must be treated as security and operations boundaries rather than UI details.

## Persona findings

### Architect — GO (9/10)

Place the REST edge and static client under `gflow_cli.ui`; keep generation in the
existing queue/worker. The GUI must never instantiate `FlowApiClient` directly.
Serve local assets from package resources so the wheel has no Node toolchain.

### Security / reCAPTCHA — CAUTION (8/10)

Require an explicit administrator password, compare it in constant time, issue a
short-lived HMAC-signed HttpOnly/SameSite session cookie, and protect mutations with
same-origin checks. Never return profile cookies, daemon tokens, or raw exception
messages. MCP remains bearer-token protected when exposed beyond localhost.

### Performance / Playwright — GO (8/10)

The GUI only enqueues work, so the existing per-profile worker lock and sequential
browser ownership remain intact. Polling should be modest and stop when the page is
hidden; asset lists must be paginated/lazy-loaded.

### CLI UX / Cross-platform — CAUTION (8/10)

`gflow serve` must run the FastAPI application rather than the MCP-only entry point.
New environment variables need `.env.template` and configuration documentation.
Paths shown in the UI must be display-only and never accepted as arbitrary download
targets.

### Devil's Advocate — GO (7/10)

Do not create a second desktop repo or reimplement the CLI. The smallest complete
product is an embedded responsive SPA with overview, generation, queue, library,
and settings. Defer timeline editing and direct SQLite access in a desktop shell.

## High-confidence risks

1. Exposing a daemon on `0.0.0.0` without both GUI password and MCP token would leak
   a credit-spending control surface.
2. Running CLI generations beside the daemon with the same profile can hit Chrome's
   profile lock; the UI must explain that the daemon is the single browser broker.
3. Docker can package the control plane, but live generation still needs a persisted
   authenticated Chrome profile and a display-capable/virtual-display environment.

## Conflicts resolved

- The root plan's early “CLI only” non-goal is superseded by its later explicit
  Integrated Filmmaking Studio backlog item and the shipped daemon scaffold.
- The older Tauri plan is intentionally narrowed to an embedded SPA because the user
  requested a second development of this repository and the repo avoids Node/Vite.

## Required mitigations before execute

1. Fail `gflow serve` clearly when the GUI password is unset or weak.
2. Test unauthorized API access, cookie tampering/expiry, login/logout, queue
   validation, and static-package availability before implementation is considered done.
3. Document Docker's Chrome-profile and headed-browser constraints explicitly.

## Recommended next step

Implement the authenticated REST boundary and queue repository tests first, then the
packaged SPA, deployment assets, and full quality gates.
