# Release readiness

As of 2026-11-14 the local application is a verified **simulated-scoring demonstration candidate**, not a verified real-ML or public production release. B1–B12 acceptance is 4 complete / 8 partial. Source is prepared for a safe commit and non-force push on the existing `main` branch. The final commit SHA is reported with the Git push result rather than embedded recursively in this commit.

## Prepared

The frontend production build, 36-test development browser suite, production-token smoke, backend regression suite, dependency-light shared ML tests and static checks pass. Production anonymous token enforcement, user-scoped deletion, rate/body limits, worker deadlines, input/evidence validation, safe fallback labels and no fabricated real inference are implemented. Twenty audio and seven video QA assets exist locally with tracked manifests; generated media, databases, weights and secrets remain excluded.

Backend/frontend Dockerfiles, Compose development/production/HTTPS definitions, a same-origin proxy, backend dependency snapshot, environment examples, health/readiness checks and deployment/demo runbooks are present. Docker is unavailable on this host, so these definitions have not been built or run. Python 3.11 container compatibility and Nginx/Caddy runtime configuration still require actual container verification.

## Release gates

| Gate | Current state | Exact next action |
| --- | --- | --- |
| Member A selector | Missing `ml/models/adaptive.py` in fetched upstream branches | A supplies source; fetch, review and run actual selector integration without changing Elo |
| Trained audio/visual/fusion inference | Source partially present; weights, checkpoints, classifier/fusion modules and working ML lock absent | A supplies manifests, artifacts and tested Python environment; verify CPU/int8 imports and real contract output |
| Human evaluation | No local permitted datasets/calibration labels | Provide approved data/split locations, preserve held-out groups, reproduce metrics; no retraining merely to claim success |
| Live provider | No LLM endpoint/model/key configured | Configure server-only provider credentials if desired, then test authorized text handling and failure paths |
| Manual acceptance | Automated synthetic-device coverage only | Complete Chrome/Edge × camera on/off × quiet/noisy × laptop/headset checks and 3–5 UX-only participant trials |
| Containers | Docker absent | Install/use an approved Docker host, run config/build/up, verify readiness, SPA routes, persistence, upload, deletion and restart |
| Public HTTPS | No deployment authorized or performed | Approve specific host/workspace/domain and any costs; set production secret/origin and deploy the reviewed revision |
| Demo recording | Local 234.96-second screen recording completed and verified; synthetic input/mock scoring labelled | Optional human review and approval before external sharing; public HTTPS demonstration still outstanding |

## Hosting inspection and approval boundary

Authenticated Vercel project search found no SpeakEZ project. The Render connector exposes an available workspace, but no workspace is selected/confirmed for this task. No workspace was chosen, service created, existing service modified, domain exposed or billable resource provisioned. Hosting access alone is not authorization to publish this application.

The concrete deployment options and commands are in [DEPLOYMENT.md](DEPLOYMENT.md). Docker Compose can be used locally with a separate named volume. An approved HTTPS reverse proxy can expose the frontend while the backend stays internal. Free Render services are appropriate only for a disposable mock demonstration: their local filesystem is ephemeral and persistent disks are unavailable on the free tier, so they do not satisfy SQLite data durability. [Render free-service limitations](https://render.com/docs/free).

## Operational limits

Anonymous tokens are bearer capabilities, not named accounts. Protect the stable production `APP_SECRET`; rotating it invalidates old tokens but does not erase database records. Losing browser storage loses anonymous access; no account-recovery claim is made. Existing development UUID-only records require an authorized offline migration before public use, never automatic claiming by UUID. Tokens should not be copied into URLs or logs.

Rate limits are process-local and keyed by the trusted client address. The supplied deployment runs one application process. A multi-replica deployment requires a shared limiter and inference queue; only explicitly trusted reverse proxies may supply forwarded addresses. Backend worker concurrency is one; busy processing returns 429, with adaptive selection retaining its labelled fallback. Compose's CPU/RAM caps are limits, not measured real-inference requirements.

Application deletion removes the current user's live database rows, their demo and browser replay/identity. Database backups and already-transmitted provider text require the operator/provider's separate retention process. SQLite deletion is logical, not a forensic secure erase. Raw backend audio and PDF working files are temporary; no raw video is recorded or sent by the app.

See [B1_B12_FINAL_AUDIT.md](B1_B12_FINAL_AUDIT.md), [FINAL_QA_REPORT.md](FINAL_QA_REPORT.md), [ML_INTEGRATION_STATUS.md](ML_INTEGRATION_STATUS.md), and [DEMO_SCRIPT.md](DEMO_SCRIPT.md).
