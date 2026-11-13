# ODIN simulation workspace

中文说明：[README.zh-CN.md](README.zh-CN.md).

## 1. Project

This workspace runs the Deep Space Pawnshop simulation study. Four trees sit side by side: a generic data foundation, the simulation engine, a plugin package, and the study entry points. Experiments use the repo-root `.venv` (Python 3.12 or 3.13, `numpy==2.3.4`).

| Path | Role |
| --- | --- |
| [odin-foundation/](odin-foundation/README.md) | Schemas, validation, I/O, randomness, run metadata |
| [odin-sim/](odin-sim/README.md) | Simulation engine. Source is in git. Do not edit it for a study change |
| [odin-expand/](odin-expand/README.md) | Multidimensional opinion updates, feed, warning, governance |
| [research_space/](research_space/README.md) | Structure builder, synthetic experiments, empirically anchored experiments |

`experiment_core` resolves the workspace from the directory name `research_space`. Keep that name.

| Line | Entry | Input | Runs |
| --- | --- | --- | --- |
| Synthetic V | `research_space/unreal_data_test` | Built by the script into `data/unreal_structure_data` | `output/unreal_data_output` |
| Empirical R / H | `research_space/real_data_test` | A local scrape structured by `heihe_structure` into `data/heihe_structure_data` | `output/real_data_output` |

`research_space/heihe_structure` admits and structures a local scrape. It does not simulate. The R line must not simulate, and must not fill missing opinions with 0, until stance projection is done. The H line anchors behavior on aggregate counts. Initial opinions and post text on that line are declared synthetic settings.

The three packages declare MIT in their own `pyproject.toml`. There is no root `LICENSE`. `odin-sim/` keeps its [MIT license](odin-sim/LICENSE).

Git tracks the source, configs, setup script, and these instructions. Raw scrapes, structured tables, full run trees, analysis tooling, and long design notes stay on the machine. See [.gitignore](.gitignore).

## 2. Reproduce

Run from the repo root. The interpreter is `.venv`, not whatever `python` is on `PATH`.

A full `run` overwrites matching directories under `output/`. Use `--limit` when checking the environment.

### 2.1 Environment

Python 3.12 or 3.13. `numpy` must be `2.3.4`. Network draws and initial values are pinned to that build.

```powershell
.\scripts\setup-experiment-env.ps1
```

The script creates `.venv` and installs `odin-foundation`, `odin-sim`, and `odin-expand` editable. Afterwards each package is `0.1.0` and `numpy` is `2.3.4`. If a version is wrong, stop. Do not patch the three packages to make the install pass.

### 2.2 Synthetic line

Run this first on a new machine. It does not read a scrape.

```powershell
$py = .\.venv\Scripts\python.exe
& $py research_space\unreal_data_test\run_unreal_experiment.py build-data
& $py research_space\unreal_data_test\run_unreal_experiment.py check
& $py research_space\unreal_data_test\run_unreal_experiment.py plan
& $py research_space\unreal_data_test\run_unreal_experiment.py run --limit 1
```

| Command | Writes | Simulates |
| --- | --- | --- |
| `build-data` | `data/unreal_structure_data` | no |
| `check` | nothing | no |
| `plan` | nothing | no |
| `run` | `output/unreal_data_output` | yes |

Run `run` only after `check` reports `allow_simulation=true`. Conditions that need an LLM, or that are not implemented, stay `blocked`. The full grid is 24 conditions × 3 seeds. Thresholds are not locked. Results describe the declared model only.

Details: [research_space/unreal_data_test/README.md](research_space/unreal_data_test/README.md).

### 2.3 Structure a local scrape

Do this only when `data/topic-779045-20261112-131526` is already on the machine. If it is missing, stop after the synthetic line. Do not invent posts, users, or comments.

```powershell
$env:PYTHONPATH = "$PWD\research_space\heihe_structure\src"
$py = .\.venv\Scripts\python.exe
& $py -m heihe_structure audit `
  --source "$PWD\data\topic-779045-20261112-131526" `
  --out "$PWD\data\heihe_structure_data"
& $py -m heihe_structure build `
  --source "$PWD\data\topic-779045-20261112-131526" `
  --out "$PWD\data\heihe_structure_data"
& $py -m heihe_structure verify `
  --source "$PWD\data\topic-779045-20261112-131526" `
  --out "$PWD\data\heihe_structure_data"
```

Empirical opinions stay missing. That is expected. `G2` failing in `verify` is also expected until projection exists.

Desensitization: the builder does not write nicknames, raw user ids, platform post or comment ids, titles, bodies, comments, URLs, page paths, or absolute local paths. Identifiers are salted pseudonyms. Raw text stays out (`keep_raw_text=false`). The source directory is read-only. Do not turn `null` into `0`.

Do not commit the snapshot or `data/heihe_structure_data`. Filenames and aggregate behavior stay local so they are not published next to the salt.

Details: [research_space/heihe_structure/README.md](research_space/heihe_structure/README.md).

### 2.4 Empirical experiment

Requires `data/heihe_structure_data` from section 2.3. The active line is H. R may only be `check`ed while G2 is open.

```powershell
$py = .\.venv\Scripts\python.exe
$entry = "research_space\real_data_test\run_real_experiment.py"
& $py $entry check --line R
& $py $entry check --line H
& $py $entry plan --line H --limit 2
& $py $entry run --line H --limit 1
```

R `check` should report `allow_simulation=false`. Do not bypass that gate, and do not `run --line R`.

The H grid is 13 conditions × 3 seeds. LLM conditions stay `blocked`. Report effect sizes and intervals only.

Details: [research_space/real_data_test/README.md](research_space/real_data_test/README.md).

### 2.5 Do not

- Do not commit `data/`, `output/`, any `.venv/`, archives, page dumps, or local databases.
- Do not fill in missing opinions, favorites, coins, or shares so the run looks complete.
- Do not describe synthetic output as a prediction about community users.
- Do not edit `odin-foundation`, `odin-sim`, or `odin-expand` to force a run through.

Agent prompts: [prompts/README.md](prompts/README.md).

## 3. Conclusion

Analysis is not done. This section has no finding to report.

A local pilot only shows that the model ran under the current candidate thresholds. Those thresholds are not locked. The numbers are not an effect on a live platform, and they are not a prediction about real users. Write the conclusion here after the analysis exists.
