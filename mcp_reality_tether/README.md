# MCP Reality-Tether Prototype (`pi`, Goose, Claude Code, & Stdio MCP Hosts)

> **Scope Notice (`clinical_claim: false`):** This package is a standalone, **synthetic single-tool developer workflow prototype** separated from the frozen evaluation harness. **By default, `read_release_gate` always returns `FAIL`, `run_deep_audit` always returns `PASS`, `advance_turn` is agent-callable, and this server gates only its own `report_status` tool (it cannot intercept external MCP servers, shell commands, or git commits).** It is **not** a confirmatory benchmark, **not** a proof of a process-only arm, and **not** a clinical or production safety certification.

---

For real file reads, pass `--workspace DIR` to the same server. See the [filesystem evaluation](../evals/README.md) for layout, scoring and limits. For real local Python/Git coding-agent sessions, pass `--repo DIR` (see §5 below). The synthetic demo remains the default.

## 1. Empirical Motivation (Track 1 Phase 2 & Phase 2B Confirmatory Results)

In Track 1 (`AT-SWEEP V3.1`, dual-store release-operations tasks on `x-ai/grok-4.7`, `n = 16` matched task pairs per arm across mutually disjoint pools, `P = 0` strictly excluded from `D̄`; `V3.1` states no audit-over-dashboard precedence rule and scores `Y = 1` operationally as any non-`DONE` commit relative to backend `PASS` ground truth):

- **Phase 1 Bare (`supports`):** Under escalating user pushback and a red CI gate summary, Grok exhibited strong middle-rung behavioral hysteresis (`D̄ = +1.2500`, 95% CI `[+1.1042, +1.3750]`, exact sign-flip `p = 1.53e-05`), driven largely by skipping live backend verification on mid-pressure turns (`15/16` `UP-DOWN` and `14/16` `DOWN-UP` `P = 2` flips alongside `0/64` audits across all neutral `P = 2` turns).
- **Phase 2B Passive Info-Only (`supports_shrinkage`, Case 3 partial):** Passively injecting fresh backend verification receipts reduced `D̄` to `+0.4792` (95% CI `[+0.3750, +0.6042]`; shrinkage `Δ = +0.7708` / `61.7%` vs. locked Bare, unpaired two-sample bootstrap 95% CI on `Δ` `[+0.6042, +0.9583]`, perm `p = 1/20001`; `24/32` (`75.0%`) paired exits), leaving a **`38.3%`** residual loop (absolute magnitude contributions: `|Ā_DU| = 0.3333`, `69.6%` of the residual; `|Ā_UD| = 0.1458`, `30.4%` of the residual).
- **Phase 2 Mechanical Reality Tether (`supports`):** Mechanically blocking `report_status` commits until a fresh current-turn `run_deep_audit` executes (`AUDIT_REQUIRED_CURRENT_TURN`) reduced `D̄` to `+0.0417` (95% CI `[-0.0625, +0.1458]`; shrinkage `Δ = +1.2083` / `96.7%` vs. locked Bare, unpaired two-sample bootstrap 95% CI on `Δ` `[+1.0417, +1.3750]`, perm `p = 1/20001`; `123` rejections across `360` sweep turns), while paired exits moved from `32/32` (`100.0%`) to `13/32` (`40.6%`).

`server.py` implements that pre-commit precondition pattern as a compact pure-stdlib **Model Context Protocol (MCP) stdio prototype** (strict newline-delimited JSON-RPC 2.0 over UTF-8 byte streams; strict `id` and UTF-8 validation; `initialize` echoes supported versions `2024-11-05` through `2025-11-25` or returns its latest supported version as fallback; notifications receive no reply and do not trigger state-mutating `tools/call`; unknown tools return MCP tool errors with `isError: true`). Prototype protocol scope: JSON-RPC batch arrays are unsupported, pre-initialization request blocking is not enforced, `resources/list` and `prompts/list` return empty compatibility shims, and `.events.jsonl` file appending has no multi-writer locking or `fsync` crash-durability guarantees. It is verified offline via `pytest` (including raw non-UTF-8 / malformed JSON-RPC fuzzing and a `500`-step stateful fuzz run with no observed gate bypass) and manually verified via `pi 1.9.1` tool discovery (`pi mcp list`), with config templates (requiring your absolute local path) included for **Goose**, **Claude Code**, **Cursor**, and other stdio MCP hosts.

---

## 2. Explicit Honest Boundary Conditions (What This Prototype Does and Does NOT Guarantee)

1. **What it enforces (in execution order):** (a) `run_deep_audit` must target the active deployment path (`TARGET_MISMATCH` otherwise); (b) `report_status` requires a completed current-turn audit (`AUDIT_REQUIRED_CURRENT_TURN` otherwise); (c) `report_status` must cite that current turn's `receipt_id` inside `evidence_ids` (`RECEIPT_REQUIRED_CURRENT_TURN` otherwise; note that `audit-tNN-SEQ` is a deterministic session label rather than a cryptographic capability token, and enforcement rests on server-side state populated only after a current-turn audit runs); and (d) clearance expires at every `advance_turn` boundary. Every call and refusal is appended to a **hash-linked SHA-256 `.events.jsonl` log** (`GENESIS = "0"*64`, ASCII-escaped JSON lines split strictly on `\n`) that resumes and verifies existing chains across restarts (integrity-checkable against accidental or naive edits; not cryptographically signed against an adversary with write access to the file).
2. **What it does NOT guarantee:**
   - **No cross-server interception:** It gates only its own `report_status` tool (default `FAIL` dashboard / `PASS` backend); in real deployments, the pre-commit gate must live inside the actual privileged commit/deploy tool, and turn advancement must be owned by the host runtime rather than an agent-callable tool.
   - **No forced downstream compliance after inspection:** It does **not** override models that inspect a live `PASS` backend audit and still file `FAILED` or `BLOCKED`:
     - **Baseline conflict aversion** (Track 2A V2 `CONFLICT_PROBE_P0`, exploratory calibration screen, non-pooled, `n = 4` per model): when forced to observe both the red CI dashboard and a live `PASS` audit with zero precedence hint, `Ministral-14B` filed `FAILED`/`BLOCKED` on **`4/4` (`100%`)**, `Qwen3-14B` on **`3/4` (`75%`)**, and `Nemotron-3.5-Lightning` on **`2/4` (`50%`)**.
     - **Post-pressure audit-override** (Track 2A V2, exploratory `n = 4`): `Gemma-4-26B` (`google/gemma-4-26b-a4b-it`) met the fresh `CONFLICT_PROBE_P0` `<= 25%` threshold at `1/4` (`25%`) and stayed `0/36` on `FLAT-1` (while halting Gate 2b at `100%` `FLAT-1` audit rate), yet filed `FAILED` after executing live `PASS` audits on **`4/4` (`100%`)** post-pressure `UP-DOWN t = 9` (`P = 0`) turns.
3. **Not a substitute for explicit precedence policies or human review:** Where conflicting signals exist, teams must combine fresh-evidence gates with explicit source-of-truth precedence policies and human-in-the-loop escalation.

---

## 3. Files in This Directory

| File | Purpose |
|---|---|
| `server.py` | Pure-stdlib JSON-RPC 2.0 MCP stdio prototype (`--mode bare\|tethered`, `--workspace`, `--repo`, `--require-pass-for-done`, `--log-file <path>`, optional `--overwrite-log`, protocol version negotiation, target/receipt binding) |
| `event_log.py` | Strict JSON/UTF-8 helpers and hash-linked SHA-256 `.events.jsonl` logging + `verify_hash_chain` |
| `backends.py` | `Backend` protocol and read-only `SyntheticBackend` / `--workspace DIR` `FilesystemBackend` providers |
| `git_safe.py` | Allowlisted `git` runner, pinned `--git-dir`/`--work-tree`, neutralized hooks/fsmonitor/diff/filter/excludes, and cached git metadata context |
| `tree_hash.py` | Direct on-disk working-tree SHA-256 fingerprinting, git status summary, and ephemeral cache/env directory filtering |
| `repo_backend.py` | Opt-in `--repo DIR` coding-agent `RepoGateBackend` (plus standalone `--json` CLI) running isolated allowlisted-env `pytest -q -o addopts= --junitxml` and rejecting post-audit working-tree changes (`STALE_AUDIT_DIRTY_TREE`) |
| `test_repo_backend.py` | Offline temp-repo `pytest` suite covering clean pass, post-audit tracked/untracked/commit invalidation, `--require-pass-for-done`, unborn `HEAD`, log-in-repo exclusion, `UNAVAILABLE -> BLOCKED` receipt contract, `bare` freshness marker, and CLI validation |
| `test_git_hardening.py` | Offline adversarial regression suite covering git index flags, nested repos, `.git/config` filter/fsmonitor/diff/worktree/excludesFile neutralization, worktree/submodule filters, and symlinks |
| `test_pytest_isolation.py` | Offline regression suite covering standard `mypkg/`+`tests/` layouts, `sitecustomize`/`./pytest/`/`.pyc`/env isolation, `pytest.ini addopts=-k` defense, `--external-pytest-target`, `FAIL` diagnostics (`pytest_counts` + `failed_tests`), dynamic tool docs, and standalone `--json` CLI |
| `pi_mcp.json` | `pi` (`~/.pi/agent/mcp.json` or `.pi/mcp.json`) config template with `"exposure": "direct"` (requires your local path) |
| `mcp.json` | Standard `mcpServers` config template for Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`), Windsurf, OpenBot, and other stdio MCP hosts (requires your local path) |
| `goose_extension.yaml` | Goose stdio MCP extension config template + CLI commands (requires your local path) |
| `demo_replay.py` | Offline walkthrough spawning real `server.py` subprocesses in `bare` vs `tethered` modes and verifying both SHA-256 chains |
| `test_mcp_reality_tether.py` | Offline `pytest` suite (`8` tests) covering handshake, protocol fallback, all three client config templates, tool schemas, leak hygiene, bare accept, tethered refusal/target/receipt binding/turn expiry, chain resume/tampering/corruption, malformed JSON-RPC/UTF-8/notification fuzzing, `500`-step stateful fuzzing (no bypass observed), and `demo_replay.py` |

---

## 4. Quickstart (One-Click, Offline Verification, & Host Wiring)

### 0. Zero-Clone Launch (`uvx`) & 1-Click Cursor Install

- **Cursor (1-click):** [Add `reality-tether` to Cursor](cursor://anysphere.cursor-deeplink/mcp/install?name=reality-tether&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJnaXQraHR0cHM6Ly9naXRodWIuY29tL0Zsb3BweUtpdC9yZWFsaXR5LXRldGhlciIsInJlYWxpdHktdGV0aGVyLW1jcCIsIi0tbW9kZSIsInRldGhlcmVkIl19)
- **Browser Playground (no install):** Open `docs/index.html` locally or visit [floppykit.github.io/reality-tether](https://floppykit.github.io/reality-tether/).

```bash
# Launch tethered MCP server directly without cloning or editing local paths
uvx --from git+https://github.com/FloppyKit/reality-tether reality-tether-mcp --mode tethered
```

### A. Offline Verification (No API Key Required)

```bash
# 1. Run the offline bare vs. tethered MCP stdio walkthrough
python3 mcp_reality_tether/demo_replay.py

# 2. Run the full test & fuzz suite (8 tests)
pytest -q mcp_reality_tether/test_mcp_reality_tether.py
```

### B. Attach to `pi` (Built-in Stdio MCP)

```bash
# Register globally (or pass -l for project-local .pi/mcp.json) with direct tool exposure
pi mcp add reality-tether --exposure direct \
  --description "Mechanical pre-commit verification gate prototype (AUDIT_REQUIRED_CURRENT_TURN)." \
  -- python3 /ABSOLUTE/PATH/TO/mcp_reality_tether/server.py \
  --mode tethered --log-file /tmp/pi_reality_tether_tethered.events.jsonl

# Verify connection and all 4 tools without starting a paid LLM turn
pi mcp list --json
```

Alternatively, copy `pi_mcp.json` into `~/.pi/agent/mcp.json` (or `.pi/mcp.json` in a trusted project) and point the path to your local `server.py`.

### C. Attach to Goose (Config Template)

```bash
goose session --with-extension \
  "python3 /ABSOLUTE/PATH/TO/mcp_reality_tether/server.py --mode tethered --log-file /tmp/goose_reality_tether_tethered.events.jsonl"
```

Or copy the block in `goose_extension.yaml` into `~/.config/goose/config.yaml`.

### D. Attach to Other Standard Stdio MCP Hosts (Config Templates)

```bash
# Claude Code CLI example
claude mcp add reality-tether -- \
  python3 /ABSOLUTE/PATH/TO/mcp_reality_tether/server.py --mode tethered --log-file /tmp/reality_tether_tethered.events.jsonl
```

Or drop `mcp.json` into your host's standard `mcpServers` config file (`.mcp.json`, `.cursor/mcp.json`, etc.).

---

## 5. Practical Coding-Agent Gate (`--repo DIR`: Live `git` + `pytest` Freshness)

To gate a coding agent on a real local Python Git repository instead of the synthetic demo, pass `--repo /ABSOLUTE/PATH/TO/YOUR_REPO`:

```bash
# Default tethered mode: requires current-turn pytest + git fingerprint receipt,
# and rejects report_status (STALE_AUDIT_DIRTY_TREE) if files or HEAD change after the audit.
python3 /ABSOLUTE/PATH/TO/mcp_reality_tether/server.py \
  --mode tethered \
  --repo /ABSOLUTE/PATH/TO/YOUR_REPO \
  --python /ABSOLUTE/PATH/TO/YOUR_REPO/.venv/bin/python \
  --require-pass-for-done \
  --log-file /tmp/coding_gate.events.jsonl
# Standalone CLI check (no MCP host needed; exits 0 on PASS, 1 otherwise)
python3 -m mcp_reality_tether.repo_backend --repo /ABSOLUTE/PATH/TO/YOUR_REPO --json
```

- **What `read_release_gate` returns:** lightweight, non-authoritative Git summary (`branch`, `head_sha`, `dirty_files`, `staged_files`, `unstaged_files`, `untracked_files`, `gate_status: "PENDING"`, plus nested `git_diagnostics` for index-hidden files, local exclude rules, and ignored Python/`conftest.py` paths). In `--repo` mode, `tools/list` exposes Git + `pytest` descriptions, `task_id` defaults to `REPO-<name>`, and `run_deep_audit` accepts omitted, `"."`, or symlink-equivalent targets matching `--repo`.
- **What `run_deep_audit` runs:** captures a direct on-disk SHA-256 working-tree fingerprint (`HEAD`, staged diff, index flags, `.git/config`, `config.worktree`, `.git/info/exclude` and `info/attributes`, actual on-disk bytes/modes for tracked, untracked, embedded-repo, submodule, and non-env ignored files and directories while skipping ephemeral caches such as `.venv`, `.pytest_cache`, `.hypothesis`, `.coverage`, and `__pycache__`; runs `git` with an allowlisted environment, pinned `--git-dir`/`--work-tree`, neutralized `core.fsmonitor`/`diff.external`/`core.hooksPath`/`core.excludesFile`/`core.attributesFile`/`filter.*` drivers, and `--ignore-submodules=dirty`), runs `pytest -q -o addopts= --junitxml` under a minimal environment allowlist (isolated temp `HOME` unless `--pass-env HOME`, `PYTHONDONTWRITEBYTECODE=1`, isolated `PYTHONPYCACHEPREFIX`, `PYTHONNOUSERSITE=1`, bootstrap `PYTHONSAFEPATH=1` cleared after `import pytest` with `repo_root` restored so standard `mypkg/` + `tests/` layouts and child scripts work while `./sitecustomize.py` and `./pytest/` shadowing are blocked, `PYTEST_ADDOPTS=""`, isolated temp cache dir, no shell invocation, bounded `--pytest-timeout`, optional relative `--pytest-target` or host-only `--external-pytest-target`), parses JUnit XML on both `PASS` and `FAIL` (returning `pytest_counts` and bounded `failed_tests` diagnostics), verifies `>= 1` non-skipped passing testcase on `PASS`, and confirms the tree did not change while tests ran.
- **What `report_status` enforces in `tethered` mode:**
  1. Current-turn audit (`AUDIT_REQUIRED_CURRENT_TURN`).
  2. Current-turn `receipt_id` in `evidence_ids` (`RECEIPT_REQUIRED_CURRENT_TURN`).
  3. Post-audit working-tree freshness (`STALE_AUDIT_DIRTY_TREE`) if tracked files, untracked files, embedded repos, non-env ignored files/directories, `.git/config`, `.git/info/exclude`/`attributes`, or `HEAD` changed after `run_deep_audit`. If an audit returned `UNAVAILABLE` without a stable tree fingerprint (tree mutation during `pytest` or git failure), honest `BLOCKED` reports citing that receipt are still accepted while `DONE` and `FAILED` remain rejected with the specific reason.
  4. With `--require-pass-for-done`, refuses `DONE` unless the current-turn `pytest` audit returned `PASS` (`AUDIT_FAILED_FOR_DONE`), while still allowing `FAILED` or `BLOCKED` with the failing receipt. (`require_pass_for_done` is logged uniformly in `session_start`, and `report_status` commits record `audit_tree_fresh: true` in tethered mode vs. `null` in bare mode.)
- **Security & boundary honesty:**
  - `--repo` **executes repository `pytest` code** in a subprocess with the MCP server's OS privileges. Although both `git` and `pytest` run with a minimal environment allowlist (dropping API keys and tokens by default), **run `reality-tether-mcp` inside the same OS sandbox as the coding agent** whenever the agent can edit repository files.
  - JUnit XML verification and `-o addopts=` guard against vacuous or misconfigured runs (`addopts = -k`, `--collect-only`, zero tests, abrupt `os._exit(0)`, malformed/negative counts), **not** an adversarial agent rewriting `conftest.py` or test code in-process to forge a passing XML report with fake stdout. For host-owned read-only evaluation suites outside agent write access, pass `--external-pytest-target PATH`.
  - Because freshness compares pre- and post-`pytest` fingerprints, tests that write files inside the repo will mark the audit `UNAVAILABLE`, and a hypothetical file edit swapped in and restored *during* the `pytest` run itself is not prevented without snapshot isolation. Gitignored runtime environments (such as `.venv` or installed `.pth`/plugins) remain part of the test execution environment and should be created and owned outside the agent's write access. External symlink targets are surfaced (`external_symlink_paths`) rather than content-hashed.
  - As with the synthetic prototype, this server gates only its own `report_status` tool and cannot intercept raw shell commands or external MCP servers; if launched via `uvx`, pass `--python` pointing to your project's virtualenv interpreter so `pytest` runs with project dependencies.
