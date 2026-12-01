# Deployment runbook

This is a prepared procedure, not evidence of a deployment. Docker and hosting runtime verification are still required. Do not start a public service, attach a billable disk or expose a private machine until the owner approves the specific host/workspace/domain and cost.

## Local container demonstration

Install Docker Desktop or use an approved Linux Docker host. From the repository root:

```powershell
docker compose config --quiet
docker compose build
docker compose up -d
```

Open `http://localhost:8080`. Check `/health` and `/ready`; mock readiness explicitly reports simulated=true. The backend is not published to a host port. SQLite lives in the separate `speakez-data` named volume, leaving the existing local backend database untouched. Preserve the volume when restarting; do not run destructive volume deletion to troubleshoot. First-run frontend builds download the versioned MediaPipe runtime assets, not user recordings.

Verify Home, all SPA deep links including `/dashboard` and `/resume`, native recording/upload, feedback, replay, retry, dashboard refresh, deletion, restart persistence and the camera-off contract. The Nginx image renders `BACKEND_URL` into its template; Compose defaults to `http://backend:8000`. Credentials are not compiled into frontend assets.

`backend/requirements.lock.txt` is the successfully tested Windows/Python 3.14 environment snapshot. The Dockerfile targets Python 3.11 for A's ML stack; the Linux/3.11 image still needs building. `INSTALL_ML=true` optionally installs A's current requirements, which are not pinned. A real release requires A's tested dependency lock and versioned model manifests rather than claiming that this optional build is reproducible.

## Approved HTTPS host with Compose

Create a private environment file outside Git with `APP_SECRET` (at least 32 random characters), exact `PUBLIC_ORIGIN=https://your-approved-host`, and `PUBLIC_HOSTNAME=your-approved-host`. Keep the signing secret stable across restarts. A local generation command is `python -c "import secrets; print(secrets.token_urlsafe(48))"`; store the result privately rather than pasting it in documentation.

After approval, DNS and firewall review, validate then start:

```powershell
docker compose -f docker-compose.yml -f compose.production.yaml -f compose.https.yaml config --quiet
docker compose -f docker-compose.yml -f compose.production.yaml -f compose.https.yaml up -d --build
```

Caddy obtains HTTPS for the approved hostname and proxies only the frontend; ports 80/443 are published by the HTTPS override. Keep the backend internal. Use a trusted proxy address configuration before relying on forwarded client IPs; never trust arbitrary internet-supplied X-Forwarded-For. The default Uvicorn trusted-proxy configuration is conservative. See [Docker's production override guidance](https://docs.docker.com/compose/how-tos/production/).

For real mode, provide the actual model Python sources, reviewed A5 weights, A8 classifier/fusion assets, cached ASR/VAD/HuBERT/text checkpoints and a manifest with hashes. Mount reviewed artifacts/cache read-only and retain writable model metadata directories only as required by A's source. Set `ML_MODE=real`, `ML_WARMUP=true`, `ISOLATE_PROCESSING=true`, `DEVICE=cpu`, `COMPUTE_TYPE=int8`; backend readiness must remain 503 if warmup fails or the warmed worker is terminated/restarted. Restart the service to repeat warmup after a worker failure. Do not publish an unready state as a successful real deployment. No models are downloaded automatically at request time by this packaging.

## Disposable Render HTTPS demonstration

Render supports Docker web services and managed TLS. Its free services sleep after inactivity and lose local files on restart/redeploy; free persistent disks are unavailable. Therefore use this route only for an explicitly approved disposable **mock-mode** demonstration, with the data-loss limitation visible. It is not durable production SQLite hosting. [Current free-service documentation](https://render.com/docs/free).

After the owner confirms the Render workspace and creation authorization:

1. Create a backend Docker web service from this repository, root build context, `backend/Dockerfile`, listening on 8000. Configure `APP_ENV=production`, private `APP_SECRET`, `ML_MODE=mock`, `ISOLATE_PROCESSING=true`, explicit frontend HTTPS `CORS_ORIGINS`, and an ephemeral writable SQLite URL. Never reuse a local private database.
2. Create a frontend Docker web service from `frontend/Dockerfile`, listening on 8080. Set `BACKEND_URL` to the approved backend HTTPS URL. Set backend CORS to the resulting exact frontend HTTPS origin. Secrets belong only on the backend.
3. Verify both health endpoints, token issuance, owner isolation, camera/mic permissions over HTTPS and the entire interview/retry/delete flow on laptop and phone. Verify a restart's documented ephemeral-data behavior. Record the exact deployment IDs and tested source SHA.
4. For durable data or real-model hosting, stop and obtain separate approval for suitable persistent resources and any costs. CPU/int8 inference memory and cold-start times must be measured with A's actual artifacts; they have not been measured here.

## Local GPU fallback

On A's laptop, use A's tested Python environment and supplied artifacts, validate the contract first, then start the backend with the configured device/compute type and serve the built frontend through the same-origin proxy. If internet access is needed for the demo, obtain approval for a named HTTPS tunnel and verify authentication, camera permission, upload limits and shutdown. No tunnel was opened during this sprint. Keep a clearly labelled mock demonstration available if actual model readiness fails.

## Release acceptance and rollback

Before sharing a link: verify `/ready`, inspect logs without tokens/transcripts, test camera on/off and permission denial, save/reload an answer, retry, review dashboard, delete only a disposable test identity, and confirm persistence across restarts. Back up the SQLite volume according to a documented retention policy. Deploy a reviewed Git SHA; rollback by redeploying the previous reviewed image with the same compatible data volume, never by resetting Git history or deleting the volume.
