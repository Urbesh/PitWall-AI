# PitWall AI production runbook

## Check a local release

Use Python 3.12, uv, Node 22, npm and Chrome. Run these commands in the repository root.

~~~powershell
uv sync --locked
uv run python -m unittest discover
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
uv run python scripts/verify_release.py --browser
uv run python -m uvicorn pitwall.api.production:app --port 8000 --no-proxy-headers --limit-concurrency 64
~~~

Open http://127.0.0.1:8000/ for the compiled dashboard. Production serves the API at /api and Swagger at /api/docs. The existing development server and notebooks keep their original API paths. The release verifier starts a temporary server, exercises real requests, optionally opens headless Chrome and sends 48 maximum-size simulations with up to 16 concurrent clients. Only run that load check locally. Passing --url with a base URL performs a small smoke test instead.

## Container and limits

Build with `docker build -t pitwall:local .`. Run with `docker run --rm -p 127.0.0.1:8000:8000 pitwall:local`. Keep this port behind your HTTPS reverse proxy. Configure request timeouts, per-user limits and access restrictions at the proxy. The image ignores forwarded headers. Clients sharing a proxy or NAT share a server bucket. With multiple replicas enforce a shared quota at the edge.

The container runs one Uvicorn worker. Up to 16 API requests including two simultaneous strategy or simulation requests are admitted. The general bucket allows 120 initial requests per peer and refills by 10 per second. Plans allow 16 then two per second. Duels allow six then one per second. A 429 means wait for token refill. A 503 can mean overload or unavailable data. Respect Retry-After when supplied. Bodies over 8192 bytes return 413. Slow POST uploads time out after five seconds. These limits do not bound model execution time. Monitor readiness, response latency, memory, 429s and 5xx responses before increasing traffic.

Readiness at /ready requires startup validation of scores, the model, a sample simulation, bundled assets and replay gzip integrity. It checks runtime file sizes and timestamps against startup. Restart after changing data. /api/health is a lightweight liveness check. A Docker health check by itself does not restart an unhealthy container.

## Release from GitHub Actions

Pushes to main and pull requests run checks. The workflow also runs on manual dispatch. Only manual dispatch on main can reach deployment. It uploads the smoke-tested container as a one-day artifact in this private repository. Keep the repository private. Confirm permission to distribute the bundled data before exposing it publicly.

1. Prepare a dedicated Linux x86-64 Docker host with Python 3.10+, SSH and port 8000 available on loopback. Reserve the container names pitwall and pitwall-previous. A Docker-capable SSH account has extensive host access. Use a dedicated key and a restricted host.
2. Set up the production environment with branch restrictions and release approval where available. Set PITWALL_SSH_TARGET to user@host, PITWALL_KNOWN_HOSTS to the independently verified host key line and PITWALL_SSH_KEY to the deployment key. Never commit these values.
3. Select PitWall checks and release, Run workflow, main. After checks pass, the job transfers the tested image over SSH and runs scripts/rollout.py. The single-host swap incurs downtime. Failed startup or readiness triggers an attempt to restore the old container. With no previous container, a failed initial deploy leaves the service offline.
4. Verify /ready through the proxy and run `uv run python scripts/verify_release.py --url https://your-host`. Check the UI and all five replays. For manual rollback use a retained known-good image with `python3 scripts/rollout.py pitwall:FULL_COMMIT_SHA` on the host. If interrupted, inspect docker ps -a and docker logs first. The script refuses to overwrite pitwall-previous. Restore the working container before retrying.

Local tests simulate Docker failures. Run CI and a staging deployment before relying on host-specific behavior. No cloud resources, credentials, DNS, TLS or public release are provisioned by these files.
