# B2 audit and implementation

Source: the B2 section of the original **SpeakEZ Member B (Full-Stack Lead) Prompt Playbook**, supplied in Downloads. Both playbook copies have identical bytes. The playbook was read as task reference data; its instructions about later steps, deployment, publishing, model training, and daily merges were not treated as authorization for those tasks.

| Requirement | Existing B1/B3 | Result |
| --- | --- | --- |
| Home | Combined landing/practice screen | Dedicated `/` with prominent 5-minute Daily Drill and Start Practice |
| Mode Select | Working mode buttons | Dedicated `/modes`, three modes and Resume Interview link |
| Session | Working recording/upload/sample scoring | Dedicated `/session`, preserved recorder, permission/error handling, playback and re-record |
| Feedback | Working embedded score chart and explanations | Dedicated `/feedback`, shared existing feedback component, empty state, camera-off cards |
| Resume | Missing | `/resume` with in-memory draft fields and explicitly labelled standard-session preview; no fake matcher |
| Dashboard | Missing | `/dashboard` with this tab's results, links back to feedback and a Start Drill action; clear empty state |
| Privacy | Missing | `/privacy` accurately documents current audio, simulated camera, storage, and fixture behavior; clears tab data |
| Navigation | No router or page navigation | React Router, seven navigation links, active page state, browser back/forward, deep links and unknown-route fallback |
| Theme | Rounded cards, purple/white, light only | Teal/white theme, light/dark toggle, theme-only local preference |
| Camera consent | Single simulated checkbox | Mode Select consent panel; camera choice only in app state, default off; resets on reload/new session/end; revocation also clears pending recording metadata |
| Responsive | Existing responsive practice layout | Preserved, with wrapping navigation and responsive pages tested at 375, 768 and 1440 pixels |

B2 is a navigable shell with placeholder/demo data as requested in that section. B7 resume extraction/matching, B5 live webcam inference, B6 multi-question interviewing, B8 audio timeline replay on the Feedback page, B9 adaptive retry, and B10 database-backed trends remain separate future work. Camera consent currently controls **simulated aggregates**; it does not claim that a real camera or classifier is running. No camera frames or video are requested or uploaded.

New recordings in mock mode keep the frozen success-response shape, but now have their actual decoded duration, an empty transcript and empty speech-event/explanation lists. `audio_analysis_unavailable` and `scores_and_audio_features_simulated` flags make the limitation explicit. The sample button still returns the original deterministic B1 demonstration. The score and feature numbers in recorded mock responses are deliberately synthetic UI data, not inferred measurements.

Camera preference, feedback history and resume drafts are never written to local/session storage. Only `speakez-theme` persists. Unsubmitted audio remains in the recorder component and is discarded when leaving Session or reloading. Submitted source/normalized backend audio is deleted after processing, including ML failure. Production hosting must rewrite client routes to `index.html`; Vite handles that locally.
