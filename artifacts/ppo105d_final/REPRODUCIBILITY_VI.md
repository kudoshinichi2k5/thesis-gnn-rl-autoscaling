# Reproducibility handoff

1. Attach intact `d1_train_only_v6_replay.zip` SHA `2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b`.
2. Attach frozen `final_gatgru_finetuned.pt` SHA `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`.
3. Run the single consolidated `GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb` in Kaggle with `RUN_MODE='PREFLIGHT'`.
4. After preflight, select `RUN_MODE='PREDICTIVE_ENGINEERING_SMOKE'` for exactly one 512-transition research-only smoke. This mode must output `research_only=true`, `scientific_go=false`, `deployable=false`.
5. `SCIENTIFIC_SMOKE`, `TRAIN`, `RESUME` refuse unless the verified paired-evidence gate passes. No sealed D1 TEST input is allowed.

The notebook must export `/kaggle/working/PREDICTIVE_GATGRU10X3_PPO105D_RESULTS.zip` with manifest, logs, source/checkpoint/dynamics hashes, optimizer state and validation status.

