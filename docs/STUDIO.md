# Haizhu GFlow Studio

Haizhu GFlow Studio is the administrator-protected web interface bundled with
`gflow-cli`. It uses the existing FastAPI daemon, SQLite catalog, generation queue,
and `FlowWorker`; it does not introduce a second generation implementation.

## What is included

- Responsive Chinese-language product UI with overview, creation, task queue,
  asset library, and runtime/security settings.
- Text-to-image and text-to-video submission with model, aspect, count, duration,
  seed, and existing Flow project controls.
- Queue polling, pending-task cancellation, structured failure display, and local
  image/video preview.
- An administrator login backed by a signed, short-lived HttpOnly/SameSite cookie.
- A versioned REST surface under `/api/v1` and the existing MCP-SSE surface under
  `/mcp`.

I2V/R2V uploads, timeline editing, and scene rendering remain CLI workflows for now.
The GUI does not accept arbitrary browser uploads or launch another Chrome process.

## Local start

Authenticate the Flow profile once, then configure the Studio password:

```powershell
gflow auth login --browser chrome --profile default
$env:GFLOW_GUI_ADMIN_PASSWORD = "replace-with-a-long-random-password" # pragma: allowlist secret
gflow serve --profile default --port 8000
```

Open <http://127.0.0.1:8000/> and sign in with the configured administrator
password. The password must contain at least 12 non-default characters.

For a non-local bind, set a separate daemon bearer token before starting:

```powershell
$env:GFLOW_DAEMON_TOKEN = "replace-with-an-independent-random-token"
gflow serve --host 0.0.0.0 --port 8000 --profile default
```

The administrator password protects browser REST calls. `GFLOW_DAEMON_TOKEN`
protects `/mcp` and is also the explicit guard required by the CLI before binding to
a non-loopback address. Do not reuse the same value for both secrets.

## Product workflow

1. **Log in.** The SPA is public only as a static shell; dashboard/catalog/generation
   data remains unavailable until the signed administrator session is valid.
2. **Create.** Choose image or video, write a prompt, and select model/aspect/count.
   Submitting creates a `generation_queue` row and immediately returns a task id.
3. **Monitor.** The Task view refreshes while visible. Closing or refreshing the page
   does not interrupt a task because execution is owned by `FlowWorker`.
4. **Review.** Successfully recorded local assets appear in the library. File paths
   are not exposed to the browser; authenticated file routes stream the content.

Only a pending task can be cancelled. Once processing starts, cancelling from the
browser would not safely undo a credit-spending Flow call, so the API rejects it.

## Security model

- `GFLOW_GUI_ADMIN_PASSWORD` is loaded as a Pydantic `SecretStr`, never returned by
  the API, never written to `gflow.db`, and never included in structured logs.
- Password comparison is constant-time over SHA-256 digests. Sessions are stateless,
  HMAC-signed, HttpOnly, `SameSite=Strict`, and expire after eight hours by default.
- Changing the administrator password changes the signing key and invalidates every
  existing session.
- State-changing cookie-authenticated requests reject a mismatched `Origin` header.
- The UI uses a strict same-origin Content Security Policy and loads no CDN scripts,
  remote fonts, or remote images.
- All generation remains queued. The REST layer never instantiates `FlowApiClient`
  and never reads Google session cookies.

When TLS terminates at a reverse proxy, forward the original scheme with
`X-Forwarded-Proto: https` so Uvicorn/FastAPI can mark the session cookie `Secure`.

## Docker Compose

Create an untracked `.env` with independent random secrets:

```dotenv
GFLOW_GUI_ADMIN_PASSWORD=replace-with-a-long-random-password
GFLOW_DAEMON_TOKEN=replace-with-an-independent-random-token
GFLOW_CLI_PROFILE=default
GFLOW_STUDIO_PORT=8000
```

Build and start only the Studio profile:

```bash
docker compose --profile studio up --build studio
docker compose --profile studio ps
```

The image:

- runs as non-root uid `10001`;
- installs stable Google Chrome and uses `xvfb-run` for a display-capable headed
  browser process;
- reserves 2 GiB shared memory for Chrome;
- persists `/data/gflow` and `/data/output` in named volumes;
- exposes a non-sensitive `/healthz` liveness check.

### Required Chrome profile

Docker does not remove Google's real-Chrome authentication requirement. The target
environment still needs a verified profile at
`/data/gflow/profile_<GFLOW_CLI_PROFILE>`.

The provided Xvfb command is appropriate for running an already-authenticated profile,
not for completing the one-time interactive Google sign-in. Prepare the profile in a
compatible Linux environment with a real display, then retain/bind-mount that
`GFLOW_CLI_HOME` into `/data/gflow`. Chrome cookie encryption can be OS/keyring-bound;
do not assume a profile copied from Windows or macOS will decrypt inside Linux.

For a single Windows/macOS workstation, host-native `gflow serve` is the recommended
live-generation deployment. Docker remains useful for Linux workstations, controlled
desktop servers, and CI smoke tests of the control plane.

## REST summary

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/auth/login` | Create administrator session |
| `GET /api/v1/auth/status` | Check current session |
| `POST /api/v1/auth/logout` | Clear current session |
| `GET /api/v1/dashboard` | Aggregate counts, recent tasks/assets |
| `POST /api/v1/generate` | Validate and enqueue T2I/T2V work |
| `GET /api/v1/tasks` | Filtered task list |
| `DELETE /api/v1/tasks/{id}` | Cancel a pending task |
| `GET /api/v1/assets` | Paginated image/video catalog |
| `GET /api/v1/assets/{id}/file` | Authenticated local media stream |
| `GET /api/v1/health` | Authenticated database/profile readiness |
| `GET /healthz` | Non-sensitive container liveness |

## Troubleshooting

| Symptom | Action |
|---|---|
| Server exits before binding | Set `GFLOW_GUI_ADMIN_PASSWORD` to a 12+ character non-default value |
| Non-local bind exits with code 11 | Set `GFLOW_DAEMON_TOKEN` as well |
| Login succeeds but generation fails with auth/profile error | Run `gflow auth login --browser chrome --profile <name>` in the same environment |
| Chrome reports profile locked | Stop other CLI/Studio processes using that profile, or use another profile |
| Container is healthy but generation cannot open Flow | Verify the mounted profile, Chrome availability, Xvfb/display, and existing headed-browser limitations |
| Task fails after consuming credits | Read the structured task error; do not blindly resubmit until the failure mode is understood |
