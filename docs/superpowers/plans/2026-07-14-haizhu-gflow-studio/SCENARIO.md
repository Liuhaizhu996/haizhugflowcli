# Scenario: Haizhu GFlow Studio

## Coverage map

Active dimensions: D1 session lifecycle, D4 queue resume, D5 concurrency/profile
ownership, D6 SQLite safety, D7 errors, D8 cross-platform paths, D10 container/headed
runtime, D11 validation, and D12 observability. D2/D3/D9 remain owned by the existing
worker/transport because the GUI never drives Flow directly.

## Scenario table

| # | Dimension | Scenario | Severity | Expected behaviour | Test category |
|---|---|---|---|---|---|
| 1 | D1 Auth | Password missing, wrong, or cookie tampered/expired | Critical | Server refuses startup for missing config; API returns a uniform 401 for invalid sessions | Unit + integration |
| 2 | D1 Auth | Cross-site POST attempts to enqueue work | Critical | SameSite cookie plus origin validation rejects the mutation | Integration |
| 3 | D4 Queue | Browser refresh occurs after enqueue response is lost | High | Existing task remains queryable; refresh never auto-resubmits | Integration |
| 4 | D5 Concurrency | GUI and CLI target the same Chrome profile | High | UI states the daemon is the single broker; worker remains serialized by profile lock | Documentation + unit |
| 5 | D6 Data | Empty/fresh database has no assets or tasks | High | Helpful empty states; no SQL error; migrations run through `DataStore.open` | Integration |
| 6 | D6 Data | SQLite is briefly busy while worker updates a task | Medium | API produces a typed Problem response and UI offers retry | Integration |
| 7 | D7 Errors | Worker stores an RFC 9457 failure payload | High | Task API returns a redacted structured error; UI shows recovery text | Integration + UI |
| 8 | D8 Paths | Asset path contains spaces or Unicode | High | File endpoint streams via `FileResponse`; UI never constructs a filesystem URL | Integration |
| 9 | D10 Runtime | Container starts without an authenticated profile/display | High | Health remains available; generation fails visibly with existing remediation, docs explain profile volume/Xvfb | Container smoke + docs |
| 10 | D11 Input | Empty/oversized prompt, invalid model/aspect/count/duration | High | FastAPI returns 422 and no queue row is written | Integration |
| 11 | D12 Logs | Login failure or API error is logged | High | No password, cookie, daemon token, or raw sensitive payload appears | Unit |
| 12 | UI/A11y | Keyboard-only user on 375px viewport with reduced motion | High | Skip link, visible focus, 44px controls, no horizontal scroll, motion disabled | Browser smoke |

## Must-cover before merge

1. All Critical and High scenarios above.
2. Worker queue parity for every task type accepted by the GUI.
3. Docker config validation and a public, non-sensitive health check.

## Deferred

1. Timeline editing and scene rendering — follow-up product phase.
2. SSE task events — polling is sufficient for this MVP and simpler to recover.
3. Direct browser file uploads for I2V/R2V — continue using CLI until a bounded upload
   contract and multipart dependency are reviewed.

## Suggested BDD scenarios

```gherkin
Feature: Authenticated GFlow Studio
  Scenario: Administrator logs in and submits an image generation
    Given the studio has an administrator password
    When the administrator signs in and submits a valid prompt
    Then a pending t2i task is visible in the queue

  Scenario: Anonymous visitor cannot spend credits
    Given no valid studio session
    When a generation request is posted
    Then the request is rejected and no task is created
```

## Known-issues cross-reference

- “Same profile can't be used in parallel” remains by design; the daemon is the single
  broker and the GUI does not launch a second browser.
- WAF/reCAPTCHA and headless limitations are surfaced from existing worker errors; this
  feature neither bypasses nor conceals them.
