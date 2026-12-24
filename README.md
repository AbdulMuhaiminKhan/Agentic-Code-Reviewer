# Agentic Code Reviewer

A multi-agent reviewer for pull requests that checks **security**, **error handling** and **test coverage**. It runs entirely on a local model (Ollama, `qwen2.5-coder:7b`) and is evaluated by **backtesting against real, historical CVEs** from GitHub Security Advisories, with a frozen test set, a patched-code control, confidence intervals and human labels.

**[Try the demo page](https://abdulmuhaiminkhan.github.io/Agentic-Code-Reviewer/)**: scan your own Python code with the rule-based scanner, which runs in the browser, or review four small pull requests and compare with what the model found. `python examples/build_site.py` rebuilds its data from GitHub, and `python examples/build_scanner.py` repacks the scanner after a change to `acr/scanner.py`.

**Cost: $0.** No hosted LLM API, no paid service, no cloud resources. The only network calls go to GitHub's REST API (reading diffs and advisories, and optionally posting a PR comment).

> **Honest summary (2026-10-18).** The reviewer runs end to end on a laptop RTX 4070 (8 GB). On a demo repo with planted bugs it catches **7 of 7** and approves the clean pull request. On **real** vulnerabilities, a local 7B model catches **4 of 39** application-level CVEs (pyload, Flask-AppBuilder; 3 of them published after the model's release) and **1-4 of 40** Django framework CVEs depending on configuration, and it flags already-patched code about as often as it catches. Adding a static scanner (Bandit + precise rules) in front of the AI finds more real bugs, but also more false alarms. Shown the fix being removed (a leaky upper bound) it catches 11/40 Django CVEs, so the model's unaided judgement is the bottleneck, not the pipeline. Every number below was measured; nothing is estimated.

![Results chart](docs/results.svg)

> **Pipeline fixes (2026-12-23).** Found by reading the code, then measured without a model: 11 of the 79 CVEs could never be caught in a whole-file review because the file was cut at 400 lines, 43% of made-up code quotes passed the "is this really in the diff?" check, and a serious finding could get past the pre-commit hook if another agent call had crashed. All three are fixed ([numbers](#pipeline-checks-no-model)). The CVE catch rates in this README were measured **before** these fixes and haven't been re-run.

## How it works

```mermaid
flowchart LR
    A[PR / commit / branch diff<br/>GitHub API, git or file] --> B[Diff parser<br/>line-numbered hunks]
    B --> SC[Static scanner<br/>Bandit + rules]
    SC --> C{Fan-out<br/>file x agent}
    C --> S[Security agent]
    C --> E[Error-handling agent]
    C --> T[Test-coverage agent]
    S <-.callers 2 levels up / read_file / grep.-> R[(Repo at the PR commit<br/>via git)]
    E <-.-> R
    T <-.related tests.-> R
    S --> G[Aggregate<br/>grounding, confidence, dedupe]
    E --> G
    T --> G
    G --> V[Verifier agent]
    V --> Y[Synthesizer]
    Y --> M[Markdown review / PR comment]
```

### How the data flows, step by step

1. **Get the diff.** `acr/cli.py` reads a unified diff from a file, runs `git diff base...branch` on a local repo, or asks the GitHub API for a commit or PR diff (`acr/github_client.py`). Before anything slow, it checks that Ollama is running and the model is pulled.
2. **Parse it** (`acr/diff_parser.py`). Each changed `.py` file becomes a `FileDiff`. Every line is printed with its real line number in the new file (`   15 +     query = f"..."`), because small models are bad at counting lines. Files longer than one model call are split at function boundaries, never cut off. Test files are marked so they're used as context, not reviewed.
3. **Scan** (`acr/scanner.py`, no model). Bandit plus a few precise AST rules (open redirect, path traversal, SSRF) run on the added lines. Their hits become *leads* for the security agent to confirm or dismiss, because rule-based scanners are good at patterns and bad at judgement, and LLMs are the opposite.
4. **Fan out** (`acr/graph.py`). LangGraph's `Send` creates one task per (file part × specialist). With 3 files and 3 specialists that's 9 independent LLM calls, each seeing one file with one job.
5. **Specialists** (`acr/agents.py`). Each answers in JSON matching a Pydantic schema: a short `analysis` first, then findings (line, severity, verbatim evidence, explanation, fix, confidence), plus optional `need_context` requests (`read_file`, `grep`) that the graph runs with read-only `git show` / `git grep` at the PR's commit (`acr/tools.py`), for up to 2 rounds. Deterministic context is added without asking the model: the security agent gets the **callers of each changed function, two levels up** (for example `get_supported_language_variant ← get_language_from_path ← LocaleMiddleware.process_request(request.path_info)`), and the test-coverage agent gets the related tests.
6. **Aggregate** (`acr/aggregate.py`, plain Python). *Grounding* drops any finding whose quoted evidence isn't a real added line (a bare `)` or `else:` doesn't count as a match), and snaps line numbers to the matching line. Low-confidence findings are dropped, and so are complaints that a `raise` statement "isn't caught" (raising on bad input is error handling). Duplicates (same file, nearby lines, same topic) are merged.
7. **Verify.** A second, skeptical prompt re-checks each finding. Coverage claims are checked against the same tests the specialist saw.
8. **Synthesize and render.** One last call writes a short summary and a verdict; `acr/render.py` turns everything into Markdown. If any agent call failed, the review says "⚠️ incomplete" and never approves. Changed files no agent looked at (not Python, or only deleted code) are named in the summary, and a change that only deletes Python code is never approved. With `--post`, the PR comment is created or edited in place.

### Key decisions (and what the measurements said about them)

**LangGraph over CrewAI/AutoGen.** The workflow is a fixed pipeline with one parallel map step, not an open-ended chat. LangGraph expresses that directly: typed state, an `operator.add` reducer so parallel agents append findings, `Send` for the fan-out, plain-Python nodes for anything deterministic. That explicit control flow is what makes every ablation a one-env-var switch.

**Tool requests as a JSON field, not native function calling.** A 7B local model fills one JSON schema reliably; multi-turn tool calling is much flakier.

**Code, not prompts, for anything checkable.** Grounding, confidence filtering, dedupe, the category label, severity caps, caller tracing and rendering are Python. Grounding dropped very few findings, so the model quotes code accurately.

**Every schema field required, reasoning first.** This was the most important bug found. Pydantic leaves fields with defaults out of the JSON schema's `required` list, and Ollama's constrained decoding then accepts a bare `{}`. The 7B model took that shortcut on almost every Django file (5 security findings in 80 reviews). The same lesson made every schema put its reasoning field *before* its verdict: with the boolean first, the model committed to `is_real=false` and then wrote a reason saying the bug was real. `analysis` also carries a schema-level `maxLength`, and `ACR_NUM_PREDICT` caps every answer, so a looping generation fails fast instead of hanging a review.

**The verifier trades recall for precision almost 1:1.** It is on by default because it keeps reviews readable (about 1.5 findings per clean snippet instead of 4). On the Django test set it also threw away 1-2 of the 2-3 real catches. Pick `ACR_VERIFY=0` if you prefer recall.

**Multi-agent vs one prompt.** With this model, three specialists cost 2x the time of one prompt and caught more only with the verifier off. The architecture is there for stronger models, and the ablation switch shows exactly what it buys.

**Scanner + AI, measured honestly.** The scanner alone catches 2/39 app CVEs and 1/40 Django CVEs, and flags the patched code just as often (0 clean catches). Feeding its hits to the AI as leads raised what the AI finds (Django with the verifier off: 2 → 4 of 40; the demo's missed open redirect is now caught), but the extra leads also produce extra false alarms, and with the verifier on the real-CVE numbers didn't move. The scanner is on by default (`ACR_SCANNER=1`) because it costs about a second and catches classic patterns reliably.

**Snapshot backtesting, not "revert the fix".** Reviewing the reverse of a fix commit shows the protective code being deleted, which leaks the answer (and measurably inflates recall, see below). The harness shows the vulnerable *function(s)* as newly added code, then the same functions after the fix as a control.

## Setup (Windows, PowerShell)

Requirements: Python 3.11+, Git, [Ollama](https://ollama.com/download), and ideally an NVIDIA GPU with 8 GB VRAM (CPU works, much slower).

```powershell
ollama pull qwen2.5-coder:7b          # ~4.7 GB, local and free
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt   # or requirements.lock.txt for the exact tested versions
copy .env.example .env
```

On macOS/Linux use `source .venv/bin/activate` and `cp`.

### Credentials

| What | Needed for | How |
|---|---|---|
| nothing | local diffs, local branches (`--base`), the demo, backtests on existing case files | - |
| nothing (unauthenticated, 60 requests/hour) | `--commit` / `--pr` on public repos, building datasets (a few requests per package) | - |
| `GITHUB_TOKEN` in `.env` | more than 60 requests/hour, private repos, and `--post` | Fine-grained personal access token. Read-only "Public repositories" for reading; add "Pull requests: Read and write" on **your own repo only** for `--post`. |

`.env` is in `.gitignore`. Never commit it.

## Web UI

```powershell
streamlit run ui/app.py      # opens http://127.0.0.1:8501
```

- **Review:** pick the demo, a local git branch, a pasted diff or an uploaded `.diff`, then watch live progress ("Specialist calls: 6/9"). Results come as a verdict, the funnel (raw → grounded → deduped → verified), filterable findings with evidence, explanation and fix, the findings the verifier threw away, and a Markdown download.
- **Benchmark results:** the measured backtest numbers, the chart and every report.
- **Explore runs:** any backtest run, case by case, with every finding, judge verdict and human label.

The sidebar checks that Ollama and the model are ready, and switches between multi-agent and single prompt, verifier on and off, and the confidence threshold. `.streamlit/config.toml` binds the server to `127.0.0.1` (the UI can read any local repo you point it at, so it must not be reachable from your network) and hides Streamlit's "Deploy" button.

![Review tab](docs/ui-review.jpg)
![Findings](docs/ui-findings.jpg)

## Usage (CLI)

```powershell
# Demo: a tiny repo with a planted SQL injection, a swallowed exception and untested functions
python examples/build_demo.py
python -m acr.cli --diff-file examples/demo.diff --local-repo data/demo-repo -v --out review.md

# Review a local branch against its base, no GitHub needed
python -m acr.cli --local-repo path\to\repo --base main --ref my-feature

# Review what you're about to commit (the staged version), and fail on serious findings
python -m acr.cli --local-repo . --staged --fail-on high

# Review whole files or folders, no git needed (e.g. an existing project)
python -m acr.cli --paths path\to\project

# Install it as a git pre-commit hook in one of your repos (blocks only on high/critical findings)
python -m acr.hook install path\to\repo

# Review a public commit (diff only)
python -m acr.cli --repo django/django --commit <sha>

# Review your own PR with repo tools and post the comment (needs GITHUB_TOKEN with PR write)
python -m acr.cli --repo you/yourrepo --pr 3 --local-repo . --post
```

`-v` logs each agent's raw finding count and every finding dropped by grounding, confidence or the verifier, with the reason. The CLI exits with code 2 if Ollama or the model is missing, 3 if `--fail-on` was given and a finding reached that severity (even if another agent call failed), and 1 if some agent calls failed (the review is then marked incomplete). The pre-commit hook never blocks a commit just because the reviewer couldn't run, and `git commit --no-verify` skips it.

Configuration lives in `.env` (see `.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `ACR_MODEL` | `qwen2.5-coder:7b` | any Ollama model tag |
| `ACR_NUM_CTX` | `16384` | context window. Ollama **silently truncates** beyond it. Lower to 8192 if `ollama ps` shows less than 100% GPU |
| `ACR_NUM_PREDICT` | `2048` | max tokens per answer (stops runaway generations) |
| `ACR_MODE` | `multi` | `single` = one-prompt baseline, `scanner` = static scanner only (no model) |
| `ACR_SCANNER` | `1` | `0` turns off the static-scanner leads |
| `ACR_VERIFY` | `1` | `0` turns the verifier off: more recall, much more noise |
| `ACR_MIN_CONFIDENCE` | `0.5` | findings below this are dropped |
| `ACR_MAX_CONCURRENCY` | `1` | one GPU: parallel requests just queue in Ollama |
| `ACR_SECURITY_PROMPT` | `v2` | `v1` = the original security prompt |
| `ACR_JUDGE_MODEL` | `qwen2.5-coder:7b` | model that grades backtests (humans re-label afterwards, see below) |

### Demo output (measured)

`python examples/build_demo.py` creates a two-commit repo; `python -m acr.cli --local-repo data/demo-repo --base HEAD~1 --ref HEAD` reviews it (3 files, 9 specialist calls, `qwen2.5-coder:7b`, RTX 4070 Laptop at 100% GPU, **~2 min**). It finds **all three planted problems**: the SQL injection at `app/db.py:15`, `except Exception: pass` at `app/settings.py:12`, and the untested `find_user_by_email` / `apply_coupon` / `load_settings`. One false positive remains: a "path traversal" on `load_settings(path)`, the price of the security prompt treating function arguments as attacker-controlled (which framework code needs).

## Testing

```powershell
ruff check .
ruff format --check .
pyright                    # type check (same engine as VS Code's Pylance)
pytest -q
```

`tests/test_core.py` (52 tests) covers the Streamlit app (run headless with `streamlit.testing`), plus the diff parser, grounding, dedupe and snapshot diffs; a full LangGraph run end to end; the incomplete-review path when agent calls fail; the Ollama preflight; local-branch diffs; PR-comment pagination; caller tracing; the human-label scorer; the static scanner and its leads; staged reviews and the pre-commit hook; whole-file reviews; and a regression test for every bug found in real runs (the `{}` schema shortcut, reasoning-before-verdict order, coverage claims verified against the tests, `--post` validated before the slow review). The model and GitHub are stubbed (clearly, in the test code), so the suite runs in a few seconds with no Ollama and no network. That proves the plumbing, not the model's quality: quality is what the backtests measure.

## Backtesting results

### Method

1. **Ground truth (79 real vulnerabilities in total):** GitHub Security Advisories with a fix commit that exists in a full clone of the repo and touches 1-3 non-test `.py` files.
   - **Django:** 134 cases, split once into **dev = 94** (the only cases prompts were tuned on) and **test = 40** (only ever measured), saved in `eval/splits/django.json`.
   - **Apps:** 39 cases from **pyload** (30) and **Flask-AppBuilder** (9): application code with path traversal, auth bypass, open redirect and command-injection bugs. Never used for tuning.
2. **Reviewer input:** the enclosing function(s) of the lines the fix changed, at the parent commit, presented as newly added code. The reviewer never sees the advisory, commit message or fix. Its repo tools read the repository at that same commit.
3. **Control:** the same functions at the fix commit. A reviewer that flags the patched code for the same bug is guessing.
4. **Scoring:** an LLM judge (same 7B model) proposes "same root cause?", then **every judged finding is labelled by hand** (`eval/labels/*.csv`, one note per "yes"). *Caught* = a human-confirmed finding within ±5 lines of the changed lines. *False alarm* = a human-confirmed claim of the same bug on the patched version. The judge alone was unreliable: across the Django and app runs it agreed with the labels on 97-98% of findings, but on the few that matter it called 11 findings matches of which only 6 were right in one run, and missed 7 of 16 real catches in another. Labels were reviewed twice; borderline calls are marked `BORDERLINE` in the note column, and the stricter reading was used for Django (CVE-2025-32873's "infinite loop" claim was relabelled "no" on the second pass).
5. **Statistics:** 95% Wilson confidence intervals. With 40 cases, differences of 1-2 cases are noise.

### Results

`qwen2.5-coder:7b`, RTX 4070 Laptop 8 GB at 100% GPU, multi-agent unless noted. Human-labelled.

| Benchmark · configuration | Caught (95% CI) | False alarms on patched code | Findings per clean snippet | Median latency per review |
|---|---|---|---|---|
| **Django 40 · hybrid: scanner leads + AI, verifier on** (current default) | 1/40 = 2% (0-13%) | 3/40 | 1.52 | 56 s |
| Django 40 · hybrid, verifier off | **4/40 = 10% (4-23%)** | 10/40 | 4.10 | - |
| Django 40 · scanner only (no AI) | 1/40 = 2% (0-13%) | 1/40 | 0.15 | <1 s |
| Django 40 · AI only (prompt v2, callers 2 levels, verifier on) | 1/40 = 2% (0-13%) | 2/40 | 1.50 | 55 s |
| Django 40 · AI only, verifier off | 2/40 = 5% (1-17%) | 8/40 | 4.05 | - |
| Django 40 · prompt v2, callers 1 level, verifier on | 2/40 = 5% (1-17%) | 2/40 | 1.52 | 55 s |
| Django 40 · prompt v2, callers 1 level, verifier off | 3/40 = 8% (3-20%) | 5/40 | 4.03 | 39 s |
| Django 40 · single prompt, verifier on | 0/40 = 0% (0-9%) | 3/40 | 0.90 | 28 s |
| Django 40 · before the schema fix (multi / single) | 0/40 (judge-audited only) | 0/40 | 1.98 / 0.82 | 47 s / 21 s |
| Django 40 · **reverse mode, leaky upper bound** (sees the fix being removed) | 11/40 = 28% (16-43%) | n/a | - | 36 s |
| **Apps 39 · hybrid, verifier on** (current default) | **4/39 = 10% (4-24%)** | 4/39 | 2.44 | 78 s |
| Apps 39 · hybrid, verifier off | 5/39 = 13% (6-27%) | 9/39 | 4.74 | - |
| Apps 39 · scanner only (no AI) | 2/39 = 5% (1-17%) | 3/39 | 0.15 | <1 s |
| **Apps 39 · AI only, verifier on** | **4/39 = 10% (4-24%)** | **2/39** | 2.51 | 63 s |
| Apps 39 · AI only, verifier off | 5/39 = 13% (6-27%) | 5/39 | 4.54 | - |
| Django 40 · `qwen2.5-coder:14b` | _tested, too slow on this hardware_ (see below) | | | |

"Verifier off" rows for the AI-only and hybrid configs come from the same run as their "verifier on" rows: the specialists are deterministic (temperature 0) and the verifier's rejects are judged and stored, so `python -m eval.audit score <run> --ignore-verifier` gives the verifier-off result. I checked this against a separate `ACR_VERIFY=0` run: identical.

Reports: `results/*.md`. Per-case JSON (every finding, every judge verdict, latencies) lives in the timestamped run folders, which are git-ignored because they're large.

### What the numbers say

- **A local 7B model is not a security reviewer for framework code.** 1-3 of 40 real Django CVEs, depending on settings, and it flags the patched code about as often. The catch that shows up in every run (sometimes thrown away by the verifier) is CVE-2019-14234, SQL injection through the JSONField/HStoreField key name.
- **The pipeline isn't the bottleneck.** When the diff shows the fix being removed, the same pipeline catches 11/40. What's missing is the model noticing the bug without a hint.
- **Application code is where it starts to work.** On pyload and Flask-AppBuilder it caught 4/39 with the verifier on, and **all 4 were clean catches** (the patched version was not flagged): SQL injection built from URLs (CVE-2025-55156), path traversal via a package name (CVE-2025-54802), a bypassable storage-folder check (CVE-2024-47821) and database errors shown to users (CVE-2023-34110, borderline: right spot, but the model calls it logging). 3 of those 4 were published after the model's release, so this isn't memorisation. App bugs are local: the dangerous value and the sink sit in the same function, which suits a one-file reviewer.
- **Scanner + AI is a trade, not a free win.** The scanner on its own never tells vulnerable from patched code (0 clean catches on both benchmarks). As leads for the AI it surfaced new real catches: an SSRF (CVE-2026-35187), XML entity parsing (CVE-2013-1665) and SQL built from a lookup name (CVE-2022-34265). But the verifier threw most of them away, and the extra leads added false alarms. On apps the hybrid catches 4/39 with 3 clean catches vs 4/39 with 4 clean for the AI alone: within noise.
- **Tuning on dev didn't transfer.** Two-level caller tracing raised dev recall from 1/20 to 2/20, and on the test set it moved recall from 2/40 to 1/40 (verifier on). That's all within noise, and I didn't re-tune on the test set.
- **The verifier removes signal and noise about equally;** the single prompt is 2x faster and quieter and catches nothing more.

### Pipeline checks (no model)

`python -m eval.pipeline_check` tests the plain-Python parts on the same 79 CVEs, so it's exact and takes about a minute. Before and after the December 2026 fixes:

| Check | Before | After |
|---|---|---|
| Vulnerable files reviewed whole: none of the vulnerable lines ever shown to an agent | 11/79 | **0/79** |
| Same, at least one vulnerable spot not shown | 30/79 | **0/79** |
| Made-up code quotes accepted as real (6 typical ones tried against every snippet) | 584/1344 = 43% | **0/1344** |
| Real model quotes from the labelled runs still accepted | 655/667 | 641/667 |
| Labelled real catches still accepted | 19/19 | 19/19 |

What this does **not** show: that the model catches more. Showing it the vulnerable line is necessary, not sufficient. The main benchmark was hardly affected by the 400-line cut, because it shows only the enclosing functions.

Without a local clone (`--pr` / `--commit` alone), the static scanner used to give up on most diffs, because a hunk from the middle of a function isn't valid Python. On 350 recent commits of pyload, Flask-AppBuilder and Django it found 4 of the 22 leads it finds with the full repo; now 11 of 19. (The total fell because `", ".join(...)` no longer counts as building a file path.)

### Limitations

- **Low recall on real bugs.** A 7B local model misses most subtle vulnerabilities: 4/39 app-level and 1/40 Django CVEs with the default settings.
- **False alarms.** It flags already-patched code about as often as it catches the bug. On four of my own projects, 6 of 7 security alerts were false alarms (the 7th was a real `shell=True` pattern inside a downloaded third-party dataset, not my code).
- **One file at a time.** Bugs whose input arrives through several files (most of the Django cases) are out of reach; caller tracing only goes two levels up.
- **Python only, and slow on a laptop:** about 30 seconds to 2.5 minutes per pull request.
- **Small sample.** 79 cases means wide confidence intervals (4/39 = 10%, 95% CI 4-24%).
- **No bigger model tested at scale.** A 14B model doesn't fit an 8 GB GPU (see below).
- **Grading.** The LLM judge wasn't reliable enough on its own, so results come from a manual audit of every judged finding (`eval/labels/`).

### 14B trial

`ACR_NUM_CTX=8192`, 1 test case: 656 s and 667 s per review vs 131 s / 112 s for 7B. `ollama ps` showed a 43% CPU / 57% GPU split (the ~10 GB loaded model doesn't fit in 8 GB of VRAM). Free RAM fell to 0.2 GB and the pagefile grew to 5.2 GB, so Windows was swapping. A full run would take ~15 hours, so I stopped after one case (log: `results/trial14b.log`). With 12-16 GB of VRAM it's worth running: `examples/trial_14b.sh` measures speed and memory first.

### Reproduce

```powershell
git clone https://github.com/django/django.git data/django    # FULL clone (~355 MB), not --filter=blob:none
python -m eval.build_dataset --repo django/django --package django --clone data/django --out data/cases.jsonl
python -m eval.backtest --cases data/cases.jsonl --clone data/django --split test

git clone https://github.com/pyload/pyload.git data/pyload
git clone https://github.com/dpgaspar/Flask-AppBuilder.git data/flask-appbuilder
python -m eval.build_dataset --repo pyload/pyload --package pyload-ng --clone data/pyload --out data/cases_pyload.jsonl
python -m eval.build_dataset --repo dpgaspar/Flask-AppBuilder --package flask-appbuilder --clone data/flask-appbuilder --out data/cases_fab.jsonl
Get-Content data/cases_pyload.jsonl, data/cases_fab.jsonl | Set-Content data/cases_apps.jsonl
python -m eval.backtest --cases data/cases_apps.jsonl --clone data/pyload --n 100

# Human labelling and scoring
python -m eval.audit export results/<run>                       # writes results/<run>/audit.csv, prefilled from earlier labels
python -m eval.audit score  results/<run> --labels eval/labels/django_test.csv [--ignore-verifier]

# Variants
$env:ACR_MODE="single"; python -m eval.backtest ... ; Remove-Item Env:ACR_MODE
python -m eval.backtest ... --mode reverse                      # leaky upper bound
python -m eval.backtest ... --resume results/<run>              # continue an interrupted run
python -m eval.tune_security --n 20                             # dev-only prompt loop; never tune on the test split
python -m eval.plot_results                                     # results/summary.json -> docs/results.svg
```

## On real GitHub pull requests (verified)

`python examples/build_demo_prs.py` builds a small Flask shop with four PR branches containing planted bugs, plus one clean refactor as a control. It lives at [acr-demo-shop](https://github.com/AbdulMuhaiminKhan/acr-demo-shop) (intentionally vulnerable, don't deploy it). I opened the four PRs there and ran
`python -m acr.cli --repo <you>/acr-demo-shop --pr <n> --local-repo ../acr-demo-shop --ref <branch> --post` on each (diff fetched from the GitHub API, review posted as a PR comment, about 30-160 s per PR):

| PR | Planted | Review comment |
|---|---|---|
| [#1 order search](https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/1) | SQL injection, open redirect after login | ✅ both (the open redirect was missed before the scanner and a quote-normalisation fix) |
| [#2 invoice download](https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/2) | path traversal, `except Exception: pass` | ✅ both |
| [#3 thumbnails](https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/3) | command injection (`shell=True`), untested helper | ✅ both, plus a fair path-traversal note on the upload name |
| [#4 pricing refactor](https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/4) | nothing (clean, with tests) | ✅ "Looks good" |

**7 of 7** planted bugs caught, and the clean PR approved (6 of 7 before the hybrid scanner and two grounding/dedupe fixes: the model had found the open redirect but quoted `'next'` where the code says `"next"`, and an exact-match check threw the finding away). Re-running `--post` edits the existing comment instead of adding a new one (checked on PR #4). This demo also exposed a duplicate: the error-handling agent called `shell=True` a security risk on the same line as the security agent's finding. Dedupe now merges that case.

## GitHub Action (self-hosted, manual)

`.github/workflows/review.yml` reviews a pull request on a **self-hosted runner** (your own machine with Ollama), so no hosted LLM and no paid CI minutes are involved. It is **manual-only** (Actions → Agentic code review → Run workflow → PR number): with no runner registered, an automatic `pull_request` trigger would leave every PR with a check stuck in "Queued", and GitHub advises against self-hosted runners on public repositories because pull requests could run code on your machine. Use it from a private copy. The workflow itself hasn't been run yet; the `--post` step it calls is verified above.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `error: Ollama is not reachable` | Start the Ollama app (or `ollama serve`). Check `ACR_OLLAMA_URL`. |
| `error: Model ... is not pulled` | `ollama pull qwen2.5-coder:7b` (or whatever `ACR_MODEL` says). |
| Review says "⚠️ Review incomplete" | Some agent calls failed. Run with `-v` to see which and why. |
| Very slow reviews, `ollama ps` shows e.g. `40%/60% CPU/GPU` | Other apps are using VRAM (browsers, Discord, overlays). Close them or set `ACR_NUM_CTX=8192`. |
| `UnicodeEncodeError` printing the review | The CLI forces UTF-8 output; if you pipe elsewhere, use `--out review.md`. |
| `ModuleNotFoundError: No module named 'acr'` in pytest | Run `pytest` from the repo root. |
| Many findings "dropped ungrounded" in `-v` | The model paraphrased instead of copying the line. Try a bigger model or a smaller diff. |
| `403` / rate limit from GitHub | The unauthenticated limit is 60/hour. Add `GITHUB_TOKEN` to `.env`. |
| Backtest grep/read very slow | You cloned with `--filter=blob:none`; use a full clone. |

## Project layout

```
acr/            reviewer: diff_parser, scanner (Bandit + rules), agents (prompts), tools (git read/grep/callers),
                aggregate, graph, render, config, cli, hook (git pre-commit)
ui/            Streamlit web UI (app.py); .streamlit/config.toml keeps it on localhost
eval/           build_dataset, snapshot, judge, backtest (Wilson CIs, --split/--resume/--mode),
                audit (human labels), tune_security (dev-only loop), plot_results, splits/, labels/
examples/       build_demo.py + demo.diff (planted bugs), trial_14b.sh (speed/RAM trial for bigger models)
tests/          unit, regression and integration tests (model and GitHub stubbed)
docs/           design.md (architecture, decisions, evaluation method, lessons), results.svg, UI screenshots
results/        backtest reports and summary.json
```

See [`docs/design.md`](docs/design.md) for the architecture, the design decisions and what the measurements changed.

## License

MIT, see [LICENSE](LICENSE).
