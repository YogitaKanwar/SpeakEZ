# Persistent Dashboard and demo separation

Dashboard now queries SQLite-backed answers, trends and current skill ratings. It includes recorded duration, completed-session count, feedback count, UTC daily streak, all six speech-score trend lines, skill radar, weakest three skills, Start Drill, and dated session/answer history linking to saved Feedback. Camera on/off filters use the response's actual enabled state, not merely the original consent choice.

The default view contains only recordings. An explicit view includes a user's demo sample responses. `Load 12-session demo` creates a separate, owner-scoped demonstration identity and is idempotent. Twelve dated synthetic sessions include both camera modes, trends and demo-only ratings. They cannot alter normal user ratings or drill selection. Demo duration is separately labelled; it is not recorded practice time. Another anonymous user cannot read the demo's sessions. Demo sessions are read-only through ordinary answer submission.

The database schema additions are new tables; existing sessions/answers are not dropped or rebuilt. History and feedback survive reload. Camera consent itself remains memory-only. The weak-skill fallback is deterministic and explicitly uses simulated ratings until Member A's actual scoring/adaptive code is available. Thus real improvement claims remain blocked; synthetic charts are not presented as measured progress.

Streaks currently use UTC calendar days; the UI labels that convention. Production account authentication, retention/deletion controls, parser/inference isolation, rate limiting and cross-device identity belong to B11. Deployment, Docker and HTTPS remain B12 and were not started.
