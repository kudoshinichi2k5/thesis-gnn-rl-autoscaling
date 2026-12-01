# Tests

Run the full suite from the repository root with `python -m pytest -q tests`.

- `dynamics/`: tests for action conditioned dynamics, expanded dynamics analysis, fixed step transition panels, and Kaggle dynamics input contracts.
- `pre_kaggle/`: preflight and notebook contract checks.
- Files directly under `tests/`: integration and research checks whose current paths are used by source code, documentation, or evidence manifests. Keep their paths stable until those references are updated together.

The tests use the repository root as their working directory. Some require optional scientific packages; a missing dependency is separate from a test regression.

`tests/dynamics/` was moved without editing test bodies. References to tests that remain directly under `tests/` still use their existing paths.
