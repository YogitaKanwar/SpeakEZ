# Persistent local storage

B4 uses SQLAlchemy 2.0 and SQLite, defaulting to `backend/speakez.db`; `DATABASE_URL` can select a different SQLite file. Startup only creates missing tables, never drops records. Back up the SQLite file before future schema migrations. Model 2.0 avoids a Windows policy block observed with the 2.1 binary wheel.

An unpredictable anonymous UUID in `X-User-ID` scopes sessions, answers, skill ratings and history. The browser stores this identifier locally so feedback survives refresh. This is a local anonymous identity, not production account authentication; clearing it loses browser access to that identity. Another UUID cannot read its sessions. Production authentication and abuse protection belong to B11.

`POST /sessions`, multipart `POST /answers`, `GET /sessions/{id}`, `GET /dashboard`, `POST /next-drill` and `GET /health` are available. Audio runs through the existing bounded ffmpeg conversion and temporary deletion path before the full response is stored transactionally. JSON `/api/score` remains compatible; authenticated samples are persisted as `origin=sample`. Demonstration samples are excluded from recording duration and normal skill ratings. Measured, simulated and demo skill histories have separate source labels.

Feedback links include session/answer identifiers and reload from the database. Dashboard queries persisted answers. Audio itself is never stored by this backend. Real-mode failures persist no fabricated answer. The original frozen provenance limitation and missing Member A processor remain explicit errors.

Verification at B4: 61 backend tests, 13 browser tests and production build passed. Browser tests use a separate ignored SQLite file and verify actual MediaRecorder upload, then Feedback and Dashboard retrieval after reload. Existing database records are not reset by the tests or startup.
