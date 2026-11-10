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
