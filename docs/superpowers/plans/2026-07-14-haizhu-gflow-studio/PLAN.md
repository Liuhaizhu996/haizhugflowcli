# Haizhu GFlow Studio Implementation Plan

> **For agentic workers:** Run `/gflow:status --feature haizhu-gflow-studio` to
> find the next unchecked task. Implement one task at a time. Run `/gflow:check`
> before the final commit.

**Goal:** Deliver a polished, responsive, administrator-protected GUI for creating
GFlow image/video jobs, monitoring the queue, and browsing generated assets, with
documented Docker deployment.

**Architecture:** Extend the shipped FastAPI daemon under `gflow_cli.ui`, enqueue all
generation through `QueueRepository`, and serve a framework-free packaged SPA. The GUI
never launches Playwright or calls Flow directly. Existing MCP routes remain available
and independently bearer-token protected.

**Predict verdict:** CAUTION — confidence 8/10; mitigations are included below.

## Risk register

| Severity | Risk | Mitigation |
|---|---|---|
| Critical | Credit-spending API exposed without authentication | Required 12+ character admin password, signed HttpOnly session, same-origin mutation checks |
| High | Browser profile lock contention | One daemon worker owns the profile; UI only enqueues |
| High | Container starts but live Chrome cannot generate | Persist profile/output volumes; document headed/Xvfb constraints and health/error states |
| High | GUI accepts values the worker cannot execute | Pydantic edge validation plus REST-to-worker parity tests |

## File structure

### New files

```text
src/gflow_cli/ui/auth.py                 session signing and request guards
src/gflow_cli/ui/rest.py                 authenticated REST router
src/gflow_cli/ui/schemas.py              Pydantic API contracts
src/gflow_cli/ui/static/index.html       accessible SPA shell
src/gflow_cli/ui/static/styles.css       responsive design system
src/gflow_cli/ui/static/app.js           dashboard interactions
tests/ui/test_studio_auth.py             auth/security tests
tests/ui/test_studio_rest.py             API/queue/catalog tests
Dockerfile / .dockerignore               production image
docs/STUDIO.md                            operator and user guide
```

### Modified files

```text
src/gflow_cli/ui/app.py                  mount REST/static and security headers
src/gflow_cli/worker/queue.py            list/count/cancel queue queries
src/gflow_cli/cli.py                     run the full Studio daemon
src/gflow_cli/config.py                  GUI security settings
docker-compose.yml                       Studio service and persistent volumes
.env.template / docs/CONFIGURATION.md    deployment configuration
README.md / docs/INDEX.md / CHANGELOG.md product documentation
```

## Task 1 — Test scaffold

- [x] Add red tests for password validation, login/logout, cookie tampering/expiry,
  anonymous denial, validation, enqueue, task listing/cancel, catalog listing, and
  packaged static assets.

## Task 2 — Authenticated REST foundation

- [x] Add GUI settings and session signer.
- [x] Add queue read/cancel methods.
- [x] Implement health, dashboard, assets, tasks, and generation endpoints.
- [x] Mount the router in the existing daemon without changing MCP semantics.

## Task 3 — Product GUI

- [x] Implement login, overview, create, queue, library, and settings views.
- [x] Use semantic HTML, local SVG icons, skeleton/loading/error/empty states, toasts,
  keyboard focus, reduced motion, and responsive breakpoints.
- [x] Verify at 375, 768, 1024, and 1440 px.

## Task 4 — Deployment and documentation

- [x] Add Dockerfile, compose service, healthcheck, volumes, and non-root runtime.
- [x] Document passwords, daemon token, profile transplant, browser/display limits,
  local run, and Docker run.
- [x] Update docs index, README, configuration, and changelog.

## Task 5 — Verification and delivery

- [x] Run repo hygiene, docs links, ruff fix/verify, pyright, focused tests, full tests,
  Docker config/build checks where available, and browser screenshots at desktop/mobile.
- [x] Review the final diff for secrets and unrelated changes.
- [x] Create `haizhugflowcli` on GitHub, set the remote, commit, and push.

## Definition of done

- [x] All task steps checked off.
- [x] `/gflow:check` green or any environment-only gate explicitly evidenced.
- [x] Documentation and `[Unreleased]` changelog updated.
- [x] Critical + High scenarios covered.
- [x] No untracked TODO without an issue reference.
