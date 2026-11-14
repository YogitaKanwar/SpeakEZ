# SpeakEZ ML integration status

Inspected 2026-11-14 after a safe fetch of `origin/main`, `origin/ml/adaptive-engine` and the available ML branches. The starting main commit is `c4becbf`. Existing model artifacts and data were not overwritten. No new model was trained and no dataset was downloaded for this sprint.

## Member A playbook audit

| Step | Available implementation/evidence | Local verification and missing dependency |
| --- | --- | --- |
| A1 environment | Requirements and environment-check source | Backend uses Python 3.14.10; the requested ML Python 3.11 stack is not installed. Torch, NumPy, Pandas, spaCy and other ML dependencies are absent |
| A2 datasets | Preparation scripts, loaders, citations | No SpeechOcean762, L2-ARCTIC or SEP-28k audio/index assets in the inspected project data/Downloads locations; no integrity or split audit possible |
| A3 audio | `ml/features/audio_pipeline.py` | Real lexical helpers and pause construction run against fixture source/known intervals. Whisper/VAD/acoustic inference remains unverified without dependencies/checkpoints |
| A4 features/embeddings | Batch extractor and HuBERT notebook | No local training feature tables, embeddings or matching indices |
| A5 fluency/prosody | Scoring and training source; upstream `experiments.csv` | `ml/models/fluency_best.joblib`, `prosody_best.joblib`, associated calibration/checkpoints absent. Upstream scores are not reproduced evaluation results |
| A6 disfluency | Lexical helper; API heuristic explicitly flagged | No trained classifier/source/artifact or independently reproduced per-class F1. Do not label the heuristic as trained stutter detection |
| A7 human calibration | Protocol exists in original playbook | No consented calibration set or independently rated labels available |
| A8 webcam | Browser features, parser and rule fallback | No trained classifier JSON or cross-person labeled ground truth; no gaze/posture accuracy claim |
| A9 relevance/resume | Similarity, shared rubric, matcher and config source | Three shared-rubric tests run. Actual matcher schema now adapted and evidence checked; heavy dependencies and cached sentence encoder absent. No live LLM configured |
| A10 fusion | API currently averages available fluency/prosody for delivery and returns empty model explanations | `ml/models/fusion.py`, trained fusion/calibration set and independent labels absent; this is not a verified trained multimodal model |
| A11 adaptive | API wrapper, simulations, plots and tests | `ml/models/adaptive.py` absent on both fetched main and adaptive branch. Real-selector integration test skips explicitly; backend uses documented fallback |
| A12 evaluation | Upstream experiment/relevance/simulation files | No local datasets/models to reproduce metrics, speaker splits, fairness, transfer or actual CPU/GPU latency; full evaluator/model card absent |
| A13 packaging | `ml/api.py:process_audio`, `match_resume_jd`, `next_drill` wrappers | Import fails in this environment; missing dependencies plus missing adaptive source. Real end-to-end scoring is not accepted. ML requirements remain unpinned upstream |

## Backend contract and provenance

The frozen integration is `process_audio(path, *, device, compute_type, metadata, assess_answer)`. Backend conversion provides the actual 16 kHz mono WAV and duration, then cleans up on success/failure/timeout. Real mode still fails explicitly when the callable or output is unavailable. It never substitutes the source script, sample JSON or mock scores.

Observed adaptive history comes from owner-scoped answers joined to sessions. Rows contain exactly `skill`, `score`, `difficulty`, `created_at`; the target skill and original difficulty come from `answers.response`, and scores come from the matching skill field. Running skill ratings are not observations. Explicit provenance follows the selected measured/simulated source; unlabelled valid legacy records remain eligible. Malformed historical JSON cannot abort the query.

`backend/questions.json` has 60 valid entries and uses `target_skill` rather than `skill`. The compatibility validator preserves this existing schema, the question text, and the file bytes. SHA-256 remains `92a22cf6c869cfcb4f58a53df0b102d8718f792b1ceeb5867d7abdd79ab493d6`. Exact selector skill-name compatibility still needs A's missing module. No Elo calculations were added or changed.

The actual A9 matcher emits `match_score`, `matched_skills`, `missing_skills`, `skill_evidence` and diagnostic values. The backend maps only the required values into `MatchResult`; quoted evidence must occur in the submitted resume. Its default direct feature import avoids loading the entire audio API. The keyword fallback continues to return no trained match score.

Mock scores, real model output, browser estimates, heuristic disfluency, unavailable fusion/explanations and adaptive fallback are distinguished in flags/UI. The current API forces English during ASR, so reliable automatic non-English detection is not available. The UI can display an upstream unsupported-language warning, but this is not reported as tested language recognition.

## Real human dataset evaluation

**No new real-human evaluation metrics were measured in this sprint.** Existing `ml/results/experiments.csv` is teammate-provided evidence only. Without the datasets, saved estimators, exact versions and split manifests, its numbers cannot be independently verified. No labels were invented for L2-ARCTIC, and no accent-group score difference is described as accuracy. Webcam and fusion have no suitable independent labeled evaluation data locally.

- SpeechOcean762 is published under CC BY 4.0. Obtain its actual audio, human scores and official train/test metadata before checking path integrity, speaker separation and regression metrics. [Official OpenSLR resource](https://www.openslr.org/101/).
- L2-ARCTIC is CC BY-NC 4.0 and its official access process requires the user's name, email, affiliation and license acceptance. No form was submitted. For delivery/fluency it supports prediction-gap analysis, not invented human delivery accuracy labels. [Official corpus and access terms](https://psi.engr.tamu.edu/l2-arctic-corpus/).
- SEP-28k annotations are CC BY-NC 4.0; underlying podcast recordings retain their owners' rights. A permitted subset and episode/group metadata are required before event precision/recall/F1 can be assessed. [Official repository](https://github.com/apple-aiml-research/ml-stuttering-events-dataset), [license](https://github.com/apple-aiml-research/ml-stuttering-events-dataset/blob/main/LICENSE.md).

## Exact teammate handoff

Supply `ml/models/adaptive.py` and any companion Python source; the ignore rule now permits model Python files. Supply the reviewed A5 estimator/calibration manifests and offline checkpoint locations with checksums and tested dependency pins. State explicitly whether A6, A8 and A10 are ready; provide their contracts and evaluation evidence if they are. Provide the approved dataset locations and train/test speaker manifests for reproducibility. Do not send private recordings, credentials or model weights through a source commit.

After those assets arrive: safely fetch/merge, create A's tested Python environment, pre-cache licensed models, run the full ML suite, run real synthetic-ASR and camera-off/on contract tests, then independently evaluate only permitted datasets with held-out labels. No approval to retrain or publish is implied.
