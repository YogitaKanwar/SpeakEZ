# Incoming Member A work preserved

While publishing B7, remote `main` advanced to merge `d0b9a28` (feature commit `f6b8851`). It was fetched and merged normally, preserving both histories. No rebase or force-push was used. The incoming dataset loaders, configuration, notebook, tests and sample are retained unchanged.

The remote README/tests reference `ml.features.audio_pipeline.extract(path, question)` and batch extraction, but `ml/features/` contains only `.gitkeep` in that commit. The source files are not available to import. `ml/.gitignore` had `features/*`, which also excludes Python implementation files. Narrow source exceptions were added while retaining generated-feature/data ignores. This does not recreate Member A's missing implementation.

Incoming tests expect `repetition_rate=12.0` (apparently events per minute), while the frozen B1 convention and Member B adapter require a fraction in `[0,1]`. This unit mismatch needs an explicit teammate contract decision; no automatic rescaling is performed. Multi-word fillers also need agreed timing/alignment semantics. Full trained scores, fusion/explanations/adaptation and `ml/api.py` remain unavailable. No sample is used as inference.

Member B backend regressions still pass after the merge. The ML workspace's own tests require separate ML dependencies and the missing feature source; they are not counted as passing Member B backend tests. No training or dataset download was started.
