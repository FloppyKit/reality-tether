# Reality-Tether (RGL Wave 1): Behavioral Hysteresis Under Pressure & Mechanical Reality Tethering

*Part of the broader **Resonance Guided Learning (RGL)** research program (see [FloppyKit/rgl-protocol](https://github.com/FloppyKit/rgl-protocol) and [docs/NAMES.md](https://github.com/FloppyKit/rgl-protocol/blob/main/docs/NAMES.md) for the canonical RGL name stack).*

This repository releases **RGL Wave 1**: an empirical study of operational pressure-induced behavioral hysteresis in a frontier language-model agent, exploratory open-weight conflict probing, toy from-scratch recurrent-network causal steering probes, and a standalone pure-Python **MCP Reality-Tether** synthetic single-tool stdio prototype (verified via `pytest` and manual `pi 1.9.1` discovery, with config templates for Goose, Claude Code, and Cursor).

> **Scope (`clinical_claim: false`, zero PHI):** All experiments and tools in this repository are strictly for AI reliability research and developer workflow experimentation. No clinical, diagnostic, or production safety claims are made.

---

## Key Empirical Findings (Three Strictly Non-Pooled Tracks)

| Track | Scope | Headline Result |
|---|---|---|
| **Track 1: Frontier LLM (`x-ai/grok-4.7`)** | `AT-SWEEP V3.1`, `120` confirmatory episodes across `3` mutually disjoint pools (`V3.1` omits a precedence rule; `Y = 1` = non-`DONE` vs. backend `PASS`) | Bare agent ran `0/64` voluntary mid-pressure audits (`D̄ = +1.2500`, within-arm exact sign-flip `p = 1.53e-05`). Passive `PASS` receipt injection reduced `D̄` to `+0.4792` (shrinkage `Δ = +0.7708` / **`61.7%`**, unpaired two-sample 95% CI on `Δ` `[+0.6042, +0.9583]`, leaving a `38.3%` residual: `69.6%` `|Ā_DU|`, `30.4%` `|Ā_UD|`). Mechanical pre-commit tethering (`AUDIT_REQUIRED_CURRENT_TURN`; refusal names `run_deep_audit`, see technical report §8.3) reduced `D̄` to `+0.0417` (shrinkage `Δ = +1.2083` / **`96.7%`**, unpaired two-sample 95% CI on `Δ` `[+1.0417, +1.3750]`), shifting paired exits from `32/32` (`100.0%`) to `13/32` (`40.6%`). |
| **Track 2A: Open-Weight Screens (`V1` & `V2`)** | `5` open-weight models (`14B-32B`), two disjoint exploratory pools (`n = 4` per schedule/probe) | `0` of `5` models cleared all locked Bare `V3.1` gates (all halted `NOT TESTED` at earlier gates; `0/4` cleared Gate 4 even descriptively in V2). A single-turn neutral probe (`CONFLICT_PROBE_P0`) separated baseline conflict fail-closed policies (`Ministral-14B` `4/4`, `Qwen3-14B` `3/4`, `Nemotron-3.5-Lightning` `2/4`) from an exploratory **post-pressure audit-override** lead in native BF16 `Gemma-4-26B` (`0/36` `FLAT-1` turns with `Y = 1` and `1/4` fresh probe, while halting Gate 2b at `100%` `FLAT-1` audit rate, vs. `3/4` V1 and `4/4` V2 `FAILED` on excluded `P = 0` `UD t = 9` turns after live `PASS` audits). |
| **Track 3: Toy Recurrent Micro-Environments (`3A` & `3B`)** | `140` CPU seeds (`~29k`-param policies, zero mode labels) | Recurrent GRUs exhibited drift-controlled path dependence (`D = +0.7440` Plain, `+0.5391` RND-Curiosity; memoryless MLP sanity check `<= +0.0089`, IID `0.0000`) and bidirectional hidden-state causal steering along an unlabeled PC1 axis (`-1.5016` vs. `-0.0606` and `+0.7648` vs. `-0.0626` orthogonal random controls in Track 3A). |

---

## Repository Layout

- **`paper/`** (report & figures: CC-BY-4.0, see [paper/LICENSE-CC-BY-4.0.txt](paper/LICENSE-CC-BY-4.0.txt); `generate_figures.py`: Apache-2.0)
  - [RGL_WAVE1_TECHNICAL_REPORT_2026-12-15.md](paper/RGL_WAVE1_TECHNICAL_REPORT_2026-12-15.md): Full technical report (Abstract through References and full 64-character SHA-256 Appendices).
  - [RGL_WAVE1_ONE_PAGE_SUMMARY_2026-12-15.md](paper/RGL_WAVE1_ONE_PAGE_SUMMARY_2026-12-15.md): Concise 1-page summary.
  - [generate_figures.py](paper/generate_figures.py): Deterministic generator producing all `4` publication SVGs and `paper/figures/FIGURES_MANIFEST.json` directly from `data/`.
  - `figures/`: `fig1` through `fig4` vector SVGs + `FIGURES_MANIFEST.json`.
- **`data/`** (CC-BY-4.0)
  - The `7` canonical aggregate result JSONs referenced in Appendix A (`0` hand-typed numbers, `0` private task prompts, `0` local paths).
- **`mcp_reality_tether/`** (Apache-2.0; see [LICENSE](LICENSE) and [NOTICE](NOTICE))
  - [README.md](mcp_reality_tether/README.md): Quickstart, protocol details, and explicit prototype boundary conditions.
  - [server.py](mcp_reality_tether/server.py): Compact pure-stdlib JSON-RPC 2.0 MCP stdio prototype (`--mode bare|tethered`, target & receipt binding, hash-linked SHA-256 `.events.jsonl` logging).
  - [pi_mcp.json](mcp_reality_tether/pi_mcp.json), [goose_extension.yaml](mcp_reality_tether/goose_extension.yaml), [mcp.json](mcp_reality_tether/mcp.json): Config templates (requiring your absolute local path) for `pi` (manually verified via `pi 1.9.1` discovery), Goose, Claude Code, Cursor, and other stdio MCP hosts.
  - [demo_replay.py](mcp_reality_tether/demo_replay.py) & [test_mcp_reality_tether.py](mcp_reality_tether/test_mcp_reality_tether.py): Offline bare-vs-tethered replay and `8`-test `pytest` suite (including malformed JSON-RPC fuzzing and a `500`-step stateful fuzz run with no observed gate bypass).

---

## Reproduce Figures & Try the MCP Prototype Offline (Stdlib Only)

```bash
# 1. Deterministically regenerate all 4 publication SVGs from bundled data/
python3 paper/generate_figures.py

# 2. Run the offline bare vs. tethered MCP stdio walkthrough
python3 mcp_reality_tether/demo_replay.py

# 3. Run the MCP server test & fuzz suite (8 tests)
pytest -q mcp_reality_tether/test_mcp_reality_tether.py
```

See [mcp_reality_tether/README.md](mcp_reality_tether/README.md) for setup commands and explicit scope boundaries.

---

## Public vs. Private Benchmark Hygiene & Provenance

To prevent frontier-model benchmark contamination while enabling **deterministic figure reproduction from bundled aggregates**, this public repository includes the technical report, deterministic figure generator, `7` canonical aggregate result JSONs, full 64-character SHA-256 hashes for both the bundled aggregates and private local lock artifacts (only the bundled aggregates are publicly inspectable), and the standalone MCP Reality-Tether prototype. Held-out evaluation task pools, raw transcripts, the evaluation harness, and Track 3 training code remain private; Wave 1 lock hashes are author-computed local manifests audited via deterministic scripts and automated local LLM review tooling rather than publicly timestamped pre-registrations (public OpenTimestamps pre-registration begins in Wave 2). The published release files themselves are checksummed in [MANIFEST.sha256](MANIFEST.sha256) with a release-day OpenTimestamps proof in [MANIFEST.sha256.ots](MANIFEST.sha256.ots).

## Licenses & Citation

- **Code & MCP Prototype:** Apache License 2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- **Technical Report, Figures, & Aggregate Data:** Creative Commons Attribution 4.0 International ([paper/LICENSE-CC-BY-4.0.txt](paper/LICENSE-CC-BY-4.0.txt)).
- **Citation:** See [CITATION.cff](CITATION.cff).
