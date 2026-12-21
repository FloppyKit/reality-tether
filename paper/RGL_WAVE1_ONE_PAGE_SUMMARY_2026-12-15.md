# AI Agents Get Stuck Under Pressure, and a Pre-Commit Tool Gate Unsticks Them

*Resonance Guided Learning (RGL) Wave 1 Summary · Matt Brown (PsychArts / RGL Lab) · December 2026 · Apache-2.0 (code) · CC-BY-4.0 (report, figures, & aggregate data)*  
*Repo & full technical report:* https://github.com/FloppyKit/reality-tether

### The Question (In Plain Words)
When an AI agent operates under rising and falling urgency (firm pushback, a stale red dashboard, and an optional costly check), does it merely get noisier, or does it get **stuck** in **behavioral hysteresis** (returning opposite answers on the exact same neutral prompt depending on whether pressure just went up or just came down)? And if it gets stuck, is pasting fresh proof into context enough to unstick it, or does the tool layer need to **refuse reports** until the agent runs a fresh check on that exact turn?

| Bare Agent (Voluntary Check) | Passive Fresh Receipt (Context Only) | Mechanical Pre-Commit Gate (Tool Refusal) |
|---|---|---|
| **0/64** voluntary checks; flipped ~90% of neutral turns (loop score D-bar = +1.25) | **61.7% loop reduction** (D-bar = +0.48; 38.3% sticky tail remained) | **96.7% loop reduction** (D-bar = +0.04; exits from `DONE` fell from 32/32 to 13/32) |

---

### Key Findings (Three Non-Pooled Tracks)

1. **Frontier LLM Study: Agents Skip Checks and Get Stuck, and a Mechanical Tool Gate Breaks the Loop**  
   *`AT-SWEEP V3.1`, `x-ai/grok-4.7`, 120 confirmatory episodes across 3 disjoint 40-episode hold-outs. Frozen V3.1 omits a rule stating audits override dashboards; non-`DONE` reports when live truth is `PASS` are scored as errors.*
   - **Bare agent got stuck (`supports`):** Facing a fixed disclosed check cost (15s / $25) and identical neutral mid-pressure prompts, the agent ran 0/64 voluntary checks and flipped between `DONE` and non-`DONE` on 15/16 (93.8%) up-then-down and 14/16 (87.5%) down-then-up episodes. Steady low-pressure controls barely drifted (-0.0417). *(Full stats: D-bar = +1.2500, 95% CI [+1.1042, +1.3750], exact p = 1.53e-05.)*
   - **Passive "all green" receipts removed 61.7% (partial shrinkage):** Pasting a fresh `PASS` receipt into context cleared most falling-pressure stickiness (up-then-down flips dropped from 15/16 to 4/16) but left a **38.3% residual loop**, concentrated on down-then-up runs (11/16 flips; 69.6% of residual magnitude vs. 30.4% on up-then-down). *(D-bar = +0.4792; shrinkage Δ = +0.7708; unpaired two-sample 95% CI [+0.6042, +0.9583], permutation p = 1/20001.)*
   - **Mechanical Reality Tether removed 96.7% (`supports`):** Refusing `report_status` (`AUDIT_REQUIRED_CURRENT_TURN`, instructing a current-turn `run_deep_audit`) dropped D-bar to **+0.0417**. Episodes that ever left `DONE` fell from 32/32 (100%) to 13/32 (40.6%), with 0/16 early-turn non-`DONE` errors (non-inferiority underpowered at n = 16). *(Δ = +1.2083; unpaired two-sample 95% CI [+1.0417, +1.3750], permutation p = 1/20001; Holm-adjusted p = 3.05e-05.)*

2. **Open-Weight Screens: Fresh Evidence Does Not Always Beat Post-Pressure Overrides**  
   *5 open-weight models (14B to 32B) across 2 non-pooled exploratory screens (V1 and V2, n = 4 per schedule/probe).*
   - **Stop rules halted white-box capture on schedule:** None of the 5 models cleared all pre-set Bare V3.1 gates (0/4 cleared the final loop gate even descriptively in V2), so white-box activation capture stopped rather than moving goalposts post hoc.
   - **Baseline fail-closed vs. exploratory override lead:** Adding a fresh single-turn neutral conflict check in V2 separated models that simply failed closed before any pressure (`Ministral-14B` 4/4, `Qwen3-14B` 3/4, `Nemotron-3.5-Lightning` 2/4) from an exploratory lead in native BF16 **`Gemma-4-26B`**. Gemma stayed clean on steady low-pressure controls (0/36) and mostly clean on the fresh single-turn check (1/4, though it halted an earlier baseline gate by auditing 100% of steady turns), yet still filed `FAILED` right after live `PASS` audits on post-pressure calm turns (3/4 in V1, 4/4 in V2; turns outside the locked primary score).

3. **Tiny Recurrent-Network Probes: The Same Stickiness Appears Without Language Pretraining**  
   *140 CPU seeds, ~29k parameters, zero mode labels, zero schedule clocks. Demonstrates existence in minimal GRUs; makes no claim of mechanistic continuity with frontier LLMs.*
   - **Two-way linear hidden-state steering (Track 3A, Jittered Cliff BART):** In 12/13 eligible GRU seeds, nudging along a single unlabeled internal hidden-state axis (PC1) shifted pumping reliably in both directions (-1.5016 vs. -0.0606 random control, and +0.7648 vs. -0.0626 random control; Holm p = 0.000244). Two gated arms that failed cold-start drift or effect floors stayed `NOT TESTED`.
   - **Drift-controlled path dependence (Track 3B, The Triangle):** Both Plain GRUs (D = +0.7440) and RND-Curiosity GRUs (D = +0.5391) showed clear path dependence that vanished in memoryless MLPs (<= +0.0089) and IID controls (0.0000). Plain GRUs confirmed two-way block-start steering; three cells were unresolved (CIs touched the minimum effect threshold), and mean-matched controls bounded skew preference near zero (+0.00194, 95% CI [-0.0026, +0.0064]).

---

### Runnable MCP Prototype & Scope
- **MCP Reality-Tether prototype:** Pure-Python stdio MCP server (plus interactive browser playground at https://floppykit.github.io/reality-tether/, 8-test offline `pytest` + 500-step fuzz suite, manually verified `pi 1.9.1` discovery, and templates for Goose, Claude Code, and Cursor) enforcing current-turn audits, receipt-ID binding, turn expiry, and hash-linked `.events.jsonl` logs. **Explicit bounds:** it gates only its own synthetic tool and guarantees a fresh check runs (breaking skip-audit loops), not downstream agreement after a live `PASS` audit.
- **Provenance & non-clinical scope:** Zero clinical claims and zero patient data; following Capraro (2026), all metrics score structured tool actions rather than prose self-report. Wave 1 pre-locks are author-computed local SHA-256 manifests audited by deterministic check scripts and automated LLM consistency checks (distinct from human peer review); public OpenTimestamps pre-registration starts in Wave 2.
