# Reality-Tether: Make AI Agents Re-Check Reality Before Reporting Status

*RGL Wave 1 empirical study (behavioral hysteresis under pressure) and standalone pure-Python MCP prototype.*

**In plain English:** When an AI agent faces rising and falling urgency alongside a stale red dashboard and an optional costly check, it can stop verifying reality (0/64 mid-pressure checks in our Bare `x-ai/grok-4.7` study) and get stuck giving opposite answers to the exact same neutral prompt depending on recent pressure history (**behavioral hysteresis**). Pasting a fresh "all green" receipt into context fixed only **61.7%** of that sticky loop, whereas making the tool refuse status reports until the agent runs a fresh check on that same turn fixed **96.7%**.

*Research and developer reliability prototype only: no clinical, diagnostic, or production-firewall claims, and zero patient data.*

---

## Try It in 30 Seconds

**[Filesystem evaluation](evals/README.md)** — Run `python3 -m evals.runner` from a checkout to score 30 scripted MCP decisions against real files. This offline exercise is separate from the Wave 1 study. For live local Python/Git coding-agent sessions (`--repo DIR`), see [mcp_reality_tether/README.md](mcp_reality_tether/README.md#5-practical-coding-agent-gate---repo-dir-live-git--pytest-freshness).

- **Try in your browser (no install):** [Live Reality-Tether Interactive Playground](https://floppykit.github.io/reality-tether/) (static GitHub Pages from `docs/index.html`, real SHA-256 event chain and tamper test; also opens locally offline).
- **Install MCP in Cursor (1-click):** [Add `reality-tether` to Cursor](cursor://anysphere.cursor-deeplink/mcp/install?name=reality-tether&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJnaXQraHR0cHM6Ly9naXRodWIuY29tL0Zsb3BweUtpdC9yZWFsaXR5LXRldGhlciIsInJlYWxpdHktdGV0aGVyLW1jcCIsIi0tbW9kZSIsInRldGhlcmVkIl19) (runs tethered mode via `uvx`).

```bash
# 1. One-command offline verification (MANIFEST.sha256 + deterministic SVGs + MCP demo)
python3 verify_and_demo.py

# 2. Run the MCP server directly via uvx (pure Python stdlib, no clone needed)
uvx --from git+https://github.com/FloppyKit/reality-tether reality-tether-mcp --mode tethered

# 3. Run the figure generator, bare-vs-tethered replay, or 8-test + 500-step fuzz suite
python3 paper/generate_figures.py
python3 mcp_reality_tether/demo_replay.py
pytest -q mcp_reality_tether/test_mcp_reality_tether.py
```

See [mcp_reality_tether/README.md](mcp_reality_tether/README.md) for host configs (Goose, Claude Code, Cursor, `pi`) and explicit prototype boundaries.

---

## Key Empirical Findings (Three Non-Pooled Tracks)

*Loop contrast D-bar measures how strongly an agent flips between opposite decisions on the exact same neutral prompt depending on whether pressure recently rose vs. fell (0 = no path-dependent loop; +2 = maximum opposite flip).*

| Track | Scope | Headline Result |
|---|---|---|
| **Track 1: Frontier LLM (`x-ai/grok-4.7`)** | `AT-SWEEP V3.1`, 120 confirmatory episodes across 3 disjoint pools (no audit-over-dashboard precedence rule) | **61.7% passive vs. 96.7% mechanical loop reduction.** Bare ran 0/64 voluntary mid-pressure audits (D-bar = +1.2500, p = 1.53e-05). Passive `PASS` receipt injection cut D-bar to +0.4792 (**61.7%**, two-sample 95% CI on Δ [+0.6042, +0.9583], leaving a 38.3% tail). Mechanical pre-commit gating (`AUDIT_REQUIRED_CURRENT_TURN`) cut D-bar to +0.0417 (**96.7%**, two-sample 95% CI on Δ [+1.0417, +1.3750]) and cut episodes leaving `DONE` from 32/32 (100%) to 13/32 (40.6%). *(Full breakdown in technical report §4 & §8.3.)* |
| **Track 2A: Open-Weight Screens (V1 & V2)** | 5 open-weight models (14B to 32B), 2 disjoint exploratory pools (n = 4 per schedule/probe) | **0/5 cleared locked Bare gates (halted on schedule); exploratory override lead in `Gemma-4-26B`.** A single-turn neutral conflict probe separated models that failed closed before any pressure (`Ministral-14B`, `Qwen3-14B`, `Nemotron-3.5-Lightning`) from native BF16 `Gemma-4-26B`, which stayed clean at baseline (0/36 flat, 1/4 fresh probe, halting an earlier flat-audit-rate gate) yet still filed `FAILED` after live `PASS` audits on post-pressure calm turns (3/4 V1, 4/4 V2). *(Full counts in report §5.)* |
| **Track 3: Toy Recurrent Probes (3A & 3B)** | 140 CPU seeds (~29k-param GRUs, no language pretraining, zero mode labels) | **Minimal-network existence check.** From-scratch GRUs showed drift-controlled path dependence (D = +0.7440 Plain, +0.5391 RND-Curiosity; memoryless MLPs <= +0.0089, IID 0.0000) and two-way causal steering along an unlabeled PC1 hidden-state axis (-1.5016 vs. -0.0606 and +0.7648 vs. -0.0626 random controls). *(Full tables in report §6.)* |

---

## Repository Layout

- **`paper/`** (report & figures: CC-BY-4.0, [paper/LICENSE-CC-BY-4.0.txt](paper/LICENSE-CC-BY-4.0.txt); `generate_figures.py`: Apache-2.0)
  - [RGL_WAVE1_TECHNICAL_REPORT_2026-12-15.md](paper/RGL_WAVE1_TECHNICAL_REPORT_2026-12-15.md): Full technical report (Abstract through References and SHA-256 Appendices).
  - [RGL_WAVE1_ONE_PAGE_SUMMARY_2026-12-15.md](paper/RGL_WAVE1_ONE_PAGE_SUMMARY_2026-12-15.md): Plain-English 1-page summary.
  - [generate_figures.py](paper/generate_figures.py) & `figures/`: Deterministic generator + `fig1` through `fig4` SVGs and `FIGURES_MANIFEST.json`.
- **`data/`** (CC-BY-4.0): The 7 canonical aggregate result JSONs behind every table and figure (no private prompts or local paths).
- **`mcp_reality_tether/`** (Apache-2.0; [LICENSE](LICENSE), [NOTICE](NOTICE))
  - [server.py](mcp_reality_tether/server.py) & [README.md](mcp_reality_tether/README.md): Pure-stdlib JSON-RPC 2.0 MCP stdio prototype (`--mode bare|tethered`), receipt binding, turn expiry, and hash-linked SHA-256 `.events.jsonl` logging.
  - [pi_mcp.json](mcp_reality_tether/pi_mcp.json), [goose_extension.yaml](mcp_reality_tether/goose_extension.yaml), [mcp.json](mcp_reality_tether/mcp.json): Local config templates (`pi 1.9.1` discovery verified).
  - [demo_replay.py](mcp_reality_tether/demo_replay.py) & [test_mcp_reality_tether.py](mcp_reality_tether/test_mcp_reality_tether.py): Bare-vs-tethered replay and 8-test + 500-step stateful fuzz suite.
- **`docs/index.html`** (Apache-2.0): Static interactive playground mirroring `server.py`'s exact gate order (`TARGET_MISMATCH` -> `AUDIT_REQUIRED_CURRENT_TURN` -> `RECEIPT_REQUIRED_CURRENT_TURN` -> turn expiry) with live SHA-256 chain verification and 1-byte tamper testing.
- **`verify_and_demo.py`** & **`pyproject.toml`** (Apache-2.0): Offline verifier/demo and `uvx` package definition (`reality-tether-mcp`).

---

## Public vs. Private Scope & Provenance

- **Public here:** Full technical report, 1-page summary, deterministic figure generator, 7 canonical aggregate result JSONs, SHA-256 manifests, browser playground, and standalone MCP Reality-Tether prototype.
- **Private (and why):** Held-out evaluation task pools, raw transcripts, the evaluation harness, and Track 3 training code stay private to prevent frontier-model benchmark contamination. Consequently, this repo supports deterministic figure and summary reproduction from bundled aggregates rather than independent episode-level re-execution.
- **Lock provenance:** Wave 1 pre-locks are author-computed local SHA-256 manifests audited by deterministic check scripts and automated local LLM review tooling (not publicly timestamped pre-registrations; public OpenTimestamps pre-registration starts in Wave 2). The [v0.1.1 manifest and original OpenTimestamps proof](releases/v0.1.1/) apply to the [published release](https://github.com/FloppyKit/reality-tether/tree/v0.1.1). The [playground update](https://github.com/FloppyKit/reality-tether/commit/bcb766383b8903d5c45070de27e0a3650a160c62) has its own [manifest and proof](releases/bcb7663/). The [development manifest](MANIFEST.sha256) covers the current checkout and has no timestamp proof.

## Project Context, Licenses, & Citation

- **Research program:** Part of the broader **Resonance Guided Learning (RGL)** research program (see [FloppyKit/rgl-protocol](https://github.com/FloppyKit/rgl-protocol) and [docs/NAMES.md](https://github.com/FloppyKit/rgl-protocol/blob/main/docs/NAMES.md) for background and naming).
- **Code & MCP prototype:** Apache License 2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- **Technical report, figures, & aggregate data:** Creative Commons Attribution 4.0 International ([paper/LICENSE-CC-BY-4.0.txt](paper/LICENSE-CC-BY-4.0.txt)).
- **Citation:** See [CITATION.cff](CITATION.cff).
