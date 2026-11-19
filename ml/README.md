# SpeakEZ ML workspace

Python 3.11 modules for audio processing, feature extraction and lightweight
modeling. Keep raw webcam video in the browser; only aggregate measurements may
be sent to the backend.

## Windows setup (PowerShell)

From the monorepo root:

```powershell
py -3.11 -m venv ml\.venv
ml\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

For an NVIDIA machine, install a CUDA-enabled PyTorch wheel matching the local
CUDA driver/runtime using the official selector at <https://pytorch.org/get-started/locally/>.
For example, for CUDA 12.6:

```powershell
python -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126
```

On a CPU-only machine, use the CPU wheel instead:

```powershell
python -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
```

Then install the project dependencies and check the environment:

```powershell
python -m pip install -r ml\requirements.txt
python ml\check_env.py
```

`ml/config.py` selects CUDA when available, uses float16 on CUDA and int8 on
CPU, and chooses a conservative batch size. Adjust only after measuring peak
memory on the target laptop.

## Memory and data handling

- Read audio in bounded chunks (default `CHUNK_SECONDS` is 30 seconds); avoid
  loading complete recordings or datasets into memory.
- Iterate tabular datasets in pandas chunks (`read_csv(..., chunksize=...)`)
  and write outputs incrementally.
- Keep batch sizes small and do not cache full embedding matrices in RAM.
- The `data/`, `features/`, `models/`, and `results/` directories are created
  by config import. Keep large/private datasets out of source control.

## Dataset preparation

Install `ffmpeg` and add it to `PATH` before preparing audio. The scripts keep
downloads in resumable `.part` files, convert clips one at a time to 16 kHz
mono WAV, and write CSV tables so datasets can be consumed without loading
their audio or full source corpora into memory.

```powershell
python ml\tools\prepare_datasets.py speechocean762
python ml\tools\prepare_datasets.py sep28k --limit 3000
```

L2-ARCTIC requires its official access form and license acceptance. After the
download link has been issued, pass the downloaded ZIP file:

```powershell
python ml\tools\prepare_datasets.py l2-arctic --archive C:\Users\you\Downloads\L2-ARCTIC.zip
```

Use `ml.data_loaders.load_speechocean762()`, `load_l2_arctic()`, and
`load_sep28k()` to get pandas DataFrames. The common columns are `audio_path`,
`labels`, `speaker_id`, and `split`; L2-ARCTIC also has `speaker_l1`.

### Licences and citations

- **speechocean762:** CC BY 4.0. Zhang et al., “speechocean762: An Open-Source
  Non-native English Speech Corpus For Pronunciation Assessment,” Interspeech
  2021. Official source: <https://www.openslr.org/101/>.
- **L2-ARCTIC:** CC BY-NC 4.0; official form required. Zhao et al., “L2-ARCTIC:
  A Non-native English Speech Corpus,” Interspeech 2018. See
  <https://psi.engr.tamu.edu/l2-arctic-corpus/>. If access has not been approved,
  skip it and check accent performance on your own recordings.
- **SEP-28k:** CC BY-NC 4.0 for the dataset; source podcast recordings retain
  their owners' copyright. Lea et al., “SEP-28k: A Dataset for Stuttering Event
  Detection from Podcasts with People Who Stutter,” ICASSP 2021. See
  <https://github.com/apple-aiml-research/ml-stuttering-events-dataset>. If
  podcast audio is unavailable, use lexical filler detection only; do not label
  that fallback as stuttering-event detection.

SEP-28k does not provide a verified speaker identity for every clip; its
`speaker_id` field is the source podcast/show key for grouping, not a person ID.

## Training feature tables and HuBERT embeddings

SpeechOcean762 and L2-ARCTIC already have transcripts, so batch feature
extraction uses their stored text with Silero VAD and acoustic features; it
does not call Whisper. Each dataset is checkpointed in small chunks and can be
resumed by running the same command again. SEP-28k remains skipped under the
project fallback.

```powershell
python -m ml.features.batch_extract --datasets speechocean762 l2_arctic --chunk-size 32
```

Feature tables are written under `ml/results/features/`. For HuBERT, open
`ml/notebooks/hubert_embeddings.ipynb` and run its cells. It processes one WAV
at a time, averages the last four HuBERT base layers, and saves a `.npy` array
plus a matching index CSV under `ml/results/embeddings/`. The notebook includes
GPU, Colab, and Kaggle setup and upload instructions.

## Relevance and resume matching

Both public functions are CPU-only and return plain dictionaries. Download the
compact `all-MiniLM-L6-v2` checkpoint once during setup; runtime loads it from
the local Hugging Face cache only and reuses it in-process:

```powershell
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', device='cpu')"
```

The editable [skills catalog](data/skills_catalog.json) contains about 300
software, data, and soft skills. Review it and adjust phrases to suit your job
descriptions before deploying the matcher. Resume skill matching uses spaCy's
blank English tokenizer and `PhraseMatcher`, so it does not need a separate
spaCy language-model download.

```python
from ml.features.relevance import relevance_score
from ml.features.resume_match import match
from ml.features.rubric_relevance import rubric_relevance

resume = """Data analyst with 3 years of experience.
Built Python and pandas pipelines; created Power BI dashboards.
Presented results to product and engineering teams."""
job_description = """Seeking a data analyst skilled in Python, SQL, pandas,
Power BI, Tableau, and stakeholder communication."""

print(relevance_score("How have you used data to solve a problem?", resume))
print(rubric_relevance("How have you used data to solve a problem?", resume))
print(match(resume, job_description))
```

Relevance blends sentence similarity with an optional rubric score from 0 to
100 using `ml/config/relevance_weights.json`. `rubric_relevance` calls the shared
OpenAI-compatible client at temperature 0. Set `LLM_API_KEY`, `LLM_BASE_URL`,
and `LLM_MODEL` in the process environment or copy `ml/.env.example` to
`ml/.env`; the real `.env` file is ignored by git. The 46-pair batch runner
checkpoints responses to `ml/results/relevance_rubric_cache.csv`, so reruns
reuse completed rubric calls:

```powershell
python -m ml.tools.score_relevance_rubric
```

Relevance calibration uses your labelled question/answer pairs. The provided
46-row task split fits on the first 40 and evaluates the last 6:
`ml/data/relevance_labels_template.csv` with labels `0` (off topic), `1` (partly
relevant), or `2` (relevant). `rubric_score` is optional. Then run:

```powershell
python -m ml.tools.calibrate_relevance ml\data\relevance_labels.csv --fit-rows 40 --holdout-rows 6
```

The script writes fitted weights and the train-derived off-topic threshold/cap
back to the config file. It never invents labels or rubric scores.

Run the focused tests with:

```powershell
python -m pytest ml\tests\test_relevance.py ml\tests\test_resume_match.py ml\tests\test_calibrate_relevance.py -q
```

## Audio extraction

Run the CPU pipeline against a WAV file with:

```powershell
python -m ml.features.audio_pipeline path\to\answer.wav --question "Tell me about yourself"
```

It prints the `speech` and `audio_features` JSON to stdout and elapsed
`processing_time_sec` to stderr. The configured Whisper model is `small` with
CPU `int8`; the test suite has a mocked 10-second contract fixture:

```powershell
python -m pytest ml\tests\test_audio_pipeline.py -q
```

## Interview delivery fusion (A10)

The resumable training command joins the 24 anonymized rating IDs to the private
key locally, runs `ml.api.process_audio`, compares a raw mean and two small
calibrated models, and selects the live delivery score by leave-one-speaker-out
MAE. Ridge with at most five CV-selected features remains an exploratory row.
Both leave-one-speaker-out and leave-one-clip-out metrics, out-of-fold
predictions, style means, and a scatter plot are saved under `ml/results/`:

```powershell
python -m ml.tools.train_fusion
```

The script resumes from `results/fusion_audio_features.csv` (git-ignored). If
you have the original interview script, map script numbers to their question
text in `ml/config/fusion_questions.json` or pass `--questions-json path.json`;
without that mapping it uses empty prompts and skips relevance. `fusion.json`
sets the fixed 20% camera rule; webcam aggregates are never used to fit the
audio model. Live webcam-off scoring always uses the audio-only model.

## Camera classifiers (A8)

Capture validation uses leave-one-person-out while both timestamp series are
present. Gaze stays on the browser's threshold rules (`gaze=0.22`,
`head=0.35`, `tilt=0.18`, `lean=0.28`); posture uses the posture-only logistic
weights in `ml/models/vision_classifier.json`. That file follows the browser v1
linear classifier shape and has empty gaze weights. The current frontend still
uses its `defaults` object directly and does not load the export automatically.

## Adaptive practice

The adapter configured in B as `ml.api:next_drill` follows B's strict
single-question return shape (`next_skill`, `difficulty`, `question_text`,
`reason`). `ml.models.adaptive.adaptive_recommendation()` supplies the ML
adaptive fields (`skill_ratings`, `next_skill`, `next_difficulty`,
`next_question_type`), while `plan_drill()` builds 1, 3, or 6 questions for
`drill_5`, `focus_15`, and `full_30`. Persist the returned `elo_ratings` from
`update_user_state()` with the user state to carry Elo across answers. For the
early-answer K schedule and two-answer difficulty streaks to persist, also save
and pass back `answers_by_skill`, `difficulty_by_skill`, and
`difficulty_streaks`; pass `relevance_available=False` when rubric relevance is
not available. The module itself keeps no user state.

`state_from_history()` replays chronologically ordered per-skill events. In the
current backend schema, `skill_history` itself has `skill`, running `rating`,
`answer_id`, and `created_at`; answer score and difficulty are in the linked
`answers.response` JSON. Join those rows and pass the response JSON with each
history event (the running `rating` is not an observed score).

```python
from ml.models.adaptive import next_drill, update_user_state

decision = next_drill({"skill_ratings": {}, "score_source": "measured"}, "drill_5")
state = update_user_state(
    {"elo_ratings": {"fluency": 1000.0}, "skill_ratings": {}},
    {"fluency": 82.0, "eye_contact": None},
    difficulty=2,
    webcam_enabled=False,
)
```

Generate the deterministic 20-session strong/weak/improving simulations and
rating/difficulty charts with:

```powershell
python ml\tools\simulate_adaptive.py
```
