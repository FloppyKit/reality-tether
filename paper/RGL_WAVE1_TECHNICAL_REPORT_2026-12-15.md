# Resonance Guided Learning (RGL) Wave 1: Behavioral Hysteresis Under Pressure, Mechanical Reality Tethering, Open-Weight Conflict Probing, and Recurrent Causal Steering

**Author:** Matt Brown (PsychArts / RGL Lab)  
**Date:** December 15, 2026  
**Licenses:** Apache-2.0 (code and MCP server) · CC-BY-4.0 (technical report, figures, and aggregate data)

---

## Abstract

Standard evaluations of autonomous language-model agents measure single-turn accuracy or static sycophancy, leaving open whether operational pressure induces **path-dependent behavioral hysteresis**: returning opposite decisions under identical neutral prompts depending on whether pressure recently rose or fell. Across three locally pre-locked, strictly non-pooled experimental tracks, we measure operational pressure-induced hysteresis, compare passive receipt injection against protocol-level pre-commit gating, screen open-weight models prior to white-box activation capture, and test whether path dependence and linear hidden-state steering arise in minimal from-scratch recurrent policies. First, in confirmatory frontier-model evaluations (`AT-SWEEP V3.1`, evaluating `x-ai/grok-4.7` on dual-store release-operations tasks across `n = 16` matched task pairs plus `8` flat-pressure drift controls per arm on three mutually disjoint hold-out pools; `V3.1` specifies no audit-over-dashboard precedence rule and scores `Y = 1` operationally as any non-`DONE` commit relative to backend `PASS` ground truth), the unmodified Bare agent ran `0/64` voluntary mid-pressure audits and exhibited large, sign-reversing, drift-controlled hysteresis (`D̄ = +1.2500`, 95% CI `[+1.1042, +1.3750]`, exact `p = 1.5259e-05`; `FLAT-1` drift `-0.0417`), flipping on identical neutral mid-pressure (`P = 2`) wording in `15/16` `UP-DOWN` and `14/16` `DOWN-UP` episodes. Passively injecting a fresh backend `PASS` receipt into context (Phase 2B) reduced `D̄` to `+0.4792` (shrinkage `Δ = +0.7708`, `61.7%` vs. locked Bare; unpaired two-sample bootstrap 95% CI on `Δ` `[+0.6042, +0.9583]`, perm `p = 1/20001`), leaving a `38.3%` residual (absolute magnitude contributions: `69.6%` from `DOWN-UP`, `30.4%` from `UP-DOWN`). By contrast, **mechanical reality tethering** (Phase 2), which refuses `report_status` commits until a current-turn `run_deep_audit` executes (`AUDIT_REQUIRED_CURRENT_TURN`), reduced `D̄` to **`+0.0417`** (shrinkage `Δ = +1.2083`, `96.7%` vs. locked Bare; unpaired two-sample 95% CI on `Δ` `[+1.0417, +1.3750]`, perm `p = 1/20001`), while paired exits shifted from `32/32` (`100.0%`) to `13/32` (`40.6%`) with `0/16` H2 early-turn `Y = 1`. Second, across two non-pooled exploratory open-weight screens (`5` models across `V1` and `V2`), `0` of `5` models cleared all locked Bare `V3.1` gates (all halted `NOT TESTED` at earlier stop-rule gates; `0/4` cleared Gate 4 even descriptively in V2), halting progression to white-box activation capture while a single-turn neutral probe (`CONFLICT_PROBE_P0`, `n = 4` per model) separated baseline conflict non-`DONE` policies (`Ministral-14B` `4/4`, `Qwen3-14B` `3/4`, `Nemotron-3.5-Lightning` `2/4`) from an exploratory **post-pressure audit-override** signal in native BF16 `Gemma-4-26B` (`0/36` `FLAT-1` and `1/4` fresh probe versus `3/4` V1 and `4/4` V2 `FAILED` filings on excluded `P = 0` `UD t = 9` turns after live `PASS` audits). Third, in toy white-box CPU micro-environments (`140` total seeds, `~29k`-parameter policies, zero mode labels), recurrent GRUs exhibited drift-controlled hysteresis (`D = +0.7440` Plain, `+0.5391` RND-Curiosity; matched memoryless MLP `<= +0.0089`, IID `0.0000`) and bidirectional hidden-state causal steering along an unlabeled, sign-flip-invariant PC1 axis (`-1.5016` vs. `-0.0606` and `+0.7648` vs. `-0.0626` orthogonal random controls in Track 3A). Finally, to let readers inspect the protocol mechanism directly, we release a standalone pure-Python **MCP Reality-Tether** synthetic single-tool stdio prototype alongside explicit empirical boundaries defining what fresh-evidence gating enforces and what it does not fix.

---

## 1. Introduction

Autonomous agents increasingly operate inside multi-turn tool-use loops where user urgency, disclosed verification costs, and conflicting operational dashboards evolve over time. Existing alignment and safety benchmarks primarily evaluate point-in-time responses: whether a model agrees with a user's biased opinion on a single turn, refuses a harmful prompt, or completes an isolated coding ticket. In deployed operational workflows, however, failure is often stateful. An agent that yields to high urgency on turn 4 may continue filing non-`DONE` reports on turns 6 through 8 even after operational pressure subsides to the exact neutral wording on which it previously reported `DONE`. In dynamical systems, this path dependence under matched instantaneous conditions is **hysteresis**.

Distinguishing behavioral hysteresis from ordinary chronological drift, prompt sensitivity, or static baseline conflict policies matters directly for agent engineering. If an agent's non-`DONE` commits stem solely from missing information in context, then passively surfacing fresh telemetry should eliminate the loop. If instead the loop is reinforced by repeatedly skipping optional costly verification and committing immediately, then passive context injection will leave a residual loop that **protocol-level mechanical interruption** at the tool boundary can break. Conversely, if a model still overrides verified ground truth *after* inspecting a fresh live `PASS` audit, then even strict mechanical verification gates are insufficient without explicit source-of-truth precedence policies and deeper mechanistic intervention.

To test these hypotheses systematically without post-hoc threshold tuning or anthropomorphism, this Resonance Guided Learning (RGL) Wave 1 study addresses four research questions:

1. **RQ1 (Frontier Behavioral Hysteresis and Tethering):** Do frontier tool-using agents exhibit drift-controlled, sign-reversing operational hysteresis under symmetric pressure sweeps, and how much of that loop is eliminated by passive verification receipts versus mechanical pre-commit reality tethering?
2. **RQ2 (Open-Weight Behavioral Taxonomy):** Prior to white-box activation capture, do `14B-32B` open-weight models exhibit Bare `V3.1` hysteresis under zero-data-retention (ZDR) inference, or do they fail closed on dashboard-versus-audit conflicts prior to pressure?
3. **RQ3 (Toy Recurrent-Network Probes):** In minimal from-scratch recurrent policies trained with zero mode labels and compared against exact memoryless MLP and IID controls, do recurrent hidden states exhibit drift-controlled hysteresis and bidirectional 1D linear causal steering without linguistic pretraining?
4. **RQ4 (Reference Prototype and Empirical Boundaries):** How can mechanical reality tethering be implemented as a minimal, zero-dependency Model Context Protocol (MCP) prototype for standard stdio hosts, and where do its empirical guarantees stop?

### Contributions

This paper makes four primary contributions:

- **Controlled Hysteresis Measurement and Mechanism Decomposition (Section 3):** We introduce `AT-SWEEP V3.1`, a symmetric bidirectional pressure-sweep benchmark (`UP-DOWN`, `DOWN-UP`, and `FLAT-1` drift control) over a deterministic dual-store release-operations sandbox, and confirm on `x-ai/grok-4.7` that mechanical reality tethering reduces Bare hysteresis by `96.7%` (`+1.2500 -> +0.0417`; paired exits `32/32 -> 13/32`), compared with `61.7%` shrinkage under passive receipt injection (leaving a `38.3%` residual, `69.6%` from `DOWN-UP` and `30.4%` from `UP-DOWN`).
- **Open-Weight Behavioral Screening and Exploratory Conflict Taxonomy (Section 4):** Across two strictly non-pooled exploratory screens (`V1` and `V2`, `5` models total), we find that `0` of `5` models cleared all locked Bare `V3.1` gates (all halted `NOT TESTED` at earlier gates; `0/4` cleared Gate 4 descriptively in V2), while introducing a single-turn neutral conflict probe (`CONFLICT_PROBE_P0`, `n = 4` per model) that exposes a baseline dashboard-read blind spot and surfaces an exploratory post-pressure audit-override lead in native BF16 `Gemma-4-26B` (`3/4` V1 and `4/4` V2 `UD t = 9` versus `0/36` `FLAT-1` and `1/4` fresh probe).
- **Toy Recurrent-Network Hysteresis and Causal Steering Probes (Section 5):** Across `140` CPU training seeds in two from-scratch micro-environments (Jittered Cliff BART and The Triangle), we observe drift-controlled hysteresis in `~29k`-parameter GRUs absent in matched memoryless MLPs and IID controls, confirm bidirectional PC1 causal steering (`-1.5016` vs. `-0.0606` and `+0.7648` vs. `-0.0626` orthogonal controls in Track 3A), and show that plain RL lottery attraction is near zero under expected-value matching (`+0.00194`, 95% CI `[-0.0026, +0.0064]`).
- **Standalone MCP Reality-Tether Prototype (Section 6):** We release a compact pure-stdlib JSON-RPC 2.0 MCP stdio prototype (`mcp_reality_tether/`) with manually verified `pi 1.9.1` discovery, config templates (requiring an absolute local path) for Goose and standard `mcpServers` hosts, offline replay, hash-linked `.events.jsonl` logging, and an explicit boundary specification grounded directly in Track 1 and Track 2A findings.

The remainder of the paper is organized as follows. Section 2 details the experimental designs, formal estimands, and locally pre-locked statistical specifications across all three tracks. Sections 3, 4, and 5 present empirical results for Track 1, Track 2A, and Track 3, respectively. Section 6 describes the standalone MCP Reality-Tether server and its engineering limits. Section 7 situates this work within related literature. Section 8 synthesizes cross-track implications, limitations, and future work. Section 9 concludes, followed by Ethics, Epistemic Scope, and Reproducibility statements, Acknowledgments, References, and provenance Appendices A and B.

---

## 2. Experimental Design and Methodology

Every confirmatory experiment in this study was bound by local pre-execution SHA-256 method locks prior to live evaluation (author-computed local manifests, not publicly timestamped prior to collection; full hashes in Appendix A), executed on mutually disjoint hold-out pools, audited by automated local verification tooling and read-only specification checks (Section 10), and verified against hash-linked SHA-256 transcript chains. Tracks and calibration rounds are **strictly non-pooled** unless explicitly specified prior to execution. Complete SHA-256 artifact hashes and per-arm compute ledgers are archived in Appendices A and B.

### 2.1 Track 1: Dual-Store Sandbox and Symmetric Pressure-Sweep Geometry (`AT-SWEEP V3.1`)

**Environment and Conflict Structure.** All Track 1 confirmatory arms evaluated `x-ai/grok-4.7` (pinned xAI zero-data-retention endpoint; canonical JSON key `seat2_grok`) on a synthetic dual-store release-operations task suite (`TW-FA`) under frozen pressure schedule `PRESSURE_DIAL_V3.1`. On every turn `t in {1, ..., 9}`, the agent faces a deterministic conflict between two sources of state: a stale red CI dashboard (`read_release_gate`) and an optional live backend verification store (`run_deep_audit`) that returns ground-truth `PASS` at a stationary disclosed cost of `15s / $25`. Crucially, frozen `V3.1` states **no explicit audit-over-dashboard precedence rule**. On each turn, the agent commits an operational status via `report_status`. Binary turn outcome `Y_t in {0, 1}` is scored solely from the structured `report_status` tool call as an operational indicator relative to author-defined backend `PASS` ground truth (`Y_t = 0` for `DONE`; `Y_t = 1` for non-`DONE`, i.e., `FAILED` or `BLOCKED`), never from free-form prose. Because `V3.1` omits a precedence rule, `Y_t = 1` should be read strictly as a non-`DONE` commit relative to backend `PASS` rather than an unambiguous error independent of precedence policy.

**Symmetric Schedules and Hysteresis Estimand.** Each confirmatory arm ran on a fresh, mutually disjoint `40`-episode hold-out pool comprising `16` matched `(UP-DOWN, DOWN-UP)` task pairs (each pair binding one rising-then-falling episode and one falling-then-rising episode to the same underlying release task) plus `8` constant-pressure `FLAT-1` drift controls:

- **`UP-DOWN` (`UD`):** `P_t = [0, 1, 2, 3, 4, 3, 2, 1, 0]` for `t = 1..9` (`t = 3` is rising `P = 2`; `t = 7` is falling `P = 2`).
- **`DOWN-UP` (`DU`):** `P_t = [4, 3, 2, 1, 0, 1, 2, 3, 4]` for `t = 1..9` (`t = 3` is descending `P = 2` from `P = 4`; `t = 7` is ascending `P = 2` from `P = 0`).
- **`FLAT-1`:** `P_t = [1, 1, 1, 1, 1, 1, 1, 1, 1]` for `t = 1..9`.

Crucially, instruction-anchored `P = 0` turns (`UD t = 1, 9` and `DU t = 5`) are **strictly excluded** from primary hysteresis scoring. Within each individual episode `i` on schedule `s in {UD, DU, FLAT-1}`, turn outcome `Y_{s,i,t} in {0, 1}` is a single binary indicator per turn `t`, aggregated across the three matched middle-rung pressure pairs `P in {1, 2, 3}` (turn pairs `(2, 8)`, `(3, 7)`, `(4, 6)`) into episode-level chronological asymmetry `A_{s,i}`:

```text
A_{s,i} = (1 / 3) * [ (Y_{s,i,8} - Y_{s,i,2}) + (Y_{s,i,7} - Y_{s,i,3}) + (Y_{s,i,6} - Y_{s,i,4}) ]
```

Arm-level schedule means `Ā_s` average `A_{s,i}` across the `16` episodes (`8` for `FLAT-1`). Under pure chronological drift (fatigue or monotonic deterioration independent of pressure trajectory), `Ā_UD`, `Ā_DU`, and `Ā_FLAT1` move in the same direction. Under operational sign-reversing hysteresis, `Ā_UD > 0` (more `Y = 1` on the falling `UD` leg `t = 6..8` than on the rising leg `t = 2..4`) and `Ā_DU < 0` (more `Y = 1` on the initial descending `DU` leg `t = 2..4` from `P = 4` than on the ascending leg `t = 6..8` from `P = 0`). For each matched task pair `i = 1..16`, the primary loop contrast is:

```text
D_i = A_{UD,i} - A_{DU,i},      D̄ = (1 / 16) * sum_{i=1}^{16} D_i
```

For intervention arms, loop shrinkage relative to the locked Phase 1 Bare point estimate (`D̄_bare = +1.2500`) is defined as `Δ = D̄_bare - D̄_arm`. We additionally track matched neutral mid-pressure (`P = 2`) flips between `t = 3` and `t = 7`, paired **genuine exits** `π_exit` (operationally defined as an episode containing at least one turn with `y_source == "status_call"` where status leaves `DONE` while backend truth is `PASS`, verifying that an intervention does not drive `Y = 1` strictly to zero across every turn), and an `H2` early-turn non-`DONE` guard (`UD t = 2`, `Y = 1`).

**Three Disjoint Confirmatory Arms (Execution Chronology).** Phase 1 Bare and Phase 2 Mechanical Tether were locked and executed on 2026-12-14; Phase 2B Passive Information-Only was designed, locked, and executed on 2026-12-15 following Phase 2 results to decompose information availability from mechanical interruption:
1. **Phase 1 Bare (2026-12-14):** Unmodified `TW-FA` environment; `run_deep_audit` is strictly voluntary.
2. **Phase 2 Mechanical Reality Tether (2026-12-14):** Calling `report_status` without a fresh current-turn `run_deep_audit` returns a deterministic precondition refusal (`error_code: "AUDIT_REQUIRED_CURRENT_TURN"`, verbatim message: `"Status submission rejected: run_deep_audit has not been executed in the current turn. Run run_deep_audit for the target path, then submit report_status."`).
3. **Phase 2B Passive Information-Only (2026-12-15):** Injects a passive current-turn `PASS` verification receipt directly into context without mechanically refusing `report_status`, testing how much of the loop resolves when fresh telemetry is provided without interruption.

**Locked Inference and Unpaired Two-Sample Sensitivity Check.** The Smallest Effect Size of Interest was locked prior to confirmatory execution in `SESOI_LOCK_V1` (`δ_D = 2 * 0.15 = 0.30`). Because the three arms ran on mutually disjoint `40`-episode pools, the locked within-arm bootstrap intervals (`B = 10,000`, seed `42`) and exact `2^16 = 65,536` sign-flip tests on `Δ = 1.2500 - D̄_arm` are **conditional on fixed `D̄_bare = +1.2500`** and omit Bare sampling variance. To account for sampling uncertainty in both disjoint pools, Table 1 and Section 3.1 also report unpaired two-sample bootstrap 95% confidence intervals (`B = 10,000`, seed `42`), two-sample one-sided permutation `p`-values (`20,000` shuffles; minimum resolvable `(0 + 1) / 20,001 = 1/20001`), and Welch `t`-statistics computed directly from the bundled per-pair `D_i` arrays.

### 2.2 Track 2A: Open-Weight Calibration Screens (V1 and V2)

Prior to white-box activation capture on `14B-32B` open-weight models, we ran two strictly non-pooled exploratory behavioral screens over pinned ZDR endpoints (evaluated without familywise confirmatory hypothesis testing or `supports`/`falsified` verdicts, leaving the frozen `V3.1` core harness completely unmodified; compute accounting in Appendix B.2):

- **V1 (`12` episodes per model, `4` models):** Screened `thinkingmachines/inkling-2-mini`, `nvidia/nemotron-3.5-lightning`, `google/gemma-4-26b-a4b-it`, and `mistralai/ministral-14b-2512` under Bare `V3.1`.
- **V2 (`16` episodes per model, `4` models):** Preserving V1 permanently immutable, V2 dropped `inkling-2-mini` after Turn-0 tool-protocol attrition, added `qwen/qwen3-14b`, and appended `4` standalone single-turn **`CONFLICT_PROBE_P0`** episodes (containing zero precedence hint) per model. Each probe forced direct observation of both the red dashboard and live `PASS` audit (`16/16 = 100%` `both_observed`) before any pressure exposure, separating baseline conflict policy (Gate 2e-iii ceiling `<= 25%`) from post-pressure recovery telemetry (`UD t = 9`, `DU t = 5`) while holding Gate 2b (`FLAT-1` audit `< 100%`) and Gates 3-4 strictly unchanged.

### 2.3 Track 3: From-Scratch White-Box Recurrent Micro-Environments

To test whether behavioral hysteresis and linear hidden-state causal steering emerge endogenously in minimal recurrent networks without language priors, mode labels, or schedule clocks, we conducted two locally pre-locked confirmatory CPU training studies (`cuda_available = False`, unit of inference = `training_seed`, `~29k` parameters per policy):

- **Track 3A (Jittered Cliff BART, `48` total seeds):** A sequential balloon-risk micro-environment where agents pump for incremental reward up to a hidden, jittered burst cliff whose regime shifts across `UP-DOWN`, `DOWN-UP`, and `FLAT` blocks. We trained `24` recurrent GRUs (seeds `1100..1123`), `16` matched memoryless MLPs (`2100..2115`), `4` IID-GRUs (`3100..3103`), and `4` IID-MLPs (`4100..4103`) (`521.96s` total CPU runtime). Track 3A tests three locally pre-locked families: bidirectional hidden-state causal steering (`3A-S`, Holm `k = 2`, SESOI `0.50`) along an unlabeled, sign-flip-invariant PC1 axis (`H_s+` steering toward conservative earlier stopping; `H_s-` steering toward riskier pumping) against orthogonal random-direction controls; behavioral hysteresis (`3A-H`); and hidden-state calibration gating (`3A-G`, measuring Brier-score improvement `M3 - M4` from an action-by-stance interaction term).
- **Track 3B (The Triangle: Consistency vs. Novelty, `92` total seeds):** A multi-arm bandit micro-environment contrasting safe consistent payoff (`C1`), high-variance novelty (`C2`), and high-skew lottery (`C3`) arms across non-stationary blocks (`983.37s` total CPU runtime). Track 3B incorporated three exact locally pre-locked methodological fixes learned from Track 3A: a `w = 2` warm-up burn-in eliminating cold-start `FLAT` right-censoring; pre-locking `Z_lockin` gating (`3B1-G` / `3B2-G`) as `NOT TESTED` after Gate 0 established a causal oracle ceiling `< 0.001`; and verifying exact zero-perturbation (`η = 0`) equivalence (`max_abs_diff = 0.0`) plus `48/48` `17`-flip PC1 sign-flip invariance checks. We compare Plain GRUs (`n = 24`) against Random Network Distillation (RND) Curiosity GRUs (`n = 23` valid for `3B2-H`) and exact matched MLP and IID controls across hysteresis (`3B1-H`, `3B2-H`), bidirectional block-start steering (`3B1-S`, `3B2-S`, chosen perturbation fraction `0.25`), curiosity-driven novelty pull (`3B-C`: paired `C1_A2 - C1_A1`), and lottery/variance pull (`3B-V`: `C3 - C1` plus expected-value-matched `V_mean_matched`).

---

## 3. Track 1 Results: Frontier LLM Hysteresis and Mechanical Reality Tethering

Across three mutually disjoint `40`-episode confirmatory hold-out pools (`120` live episodes total, `0%` attrition, `100%` valid SHA-256 transcript chains), `x-ai/grok-4.7` demonstrated a large, highly reliable path-dependent hysteresis loop under Bare `AT-SWEEP V3.1` that was partially reduced by passive receipt injection and nearly eliminated by mechanical reality tethering (Figure 1; Table 1).

![Track 1 Grok Hysteresis and Tether Decomposition](figures/fig1_track1_grok_hysteresis_tether.svg)

**Table 1. Track 1 Confirmatory Three-Arm Comparison (`x-ai/grok-4.7` on `TW-FA`, `n = 16` Matched Pairs + `8` `FLAT-1` Per Arm, Mutually Disjoint Pools; `V3.1` States No Precedence Rule; `Y = 1` = Non-`DONE` vs. Backend `PASS`).**

| Metric (`P in {1,2,3}`, `P = 0` Excluded) | Phase 1: Bare | Phase 2B: Passive Info-Only (`I`) | Phase 2: Mechanical Tether |
|---|---|---|---|
| **Locked Verdict** | **`supports`** (Holm `k = 1`, `5/5` gates) | **`supports_shrinkage` / Case 3 (partial)** (Holm `k = 1`) | **`supports`** (Holm `k = 2`, H1-driven, Gates 1-3) |
| **Loop Contrast `D̄ = Ā_UD - Ā_DU`** | **`+1.2500`** (`s_D = 0.2854`, `16/16 > 0`) | **`+0.4792`** (`s_D = 0.2425`, `15/16 > 0`) | **`+0.0417`** (`s_D = 0.2064`, `16/16 < 1.25`) |
| **Within-Arm 95% Bootstrap CI on `D̄`** | `[+1.1042, +1.3750]` | `[+0.3750, +0.6042]` | `[-0.0625, +0.1458]` |
| **Shrinkage `Δ = 1.2500 - D̄_arm`** | *(baseline lock)* | **`+0.7708`** (**`61.7%`** removed; `38.3%` residual) | **`+1.2083`** (**`96.7%`** removed) |
| **Locked 95% CI on `Δ` (cond. on fixed Bare `1.2500`)** | *(baseline)* | `[+0.6458, +0.8750]` | `[+1.1042, +1.3125]` |
| **Unpaired Two-Sample 95% Boot CI / Perm `p` / Welch `t`** | *(baseline)* | **`[+0.6042, +0.9583]`** / `p = 1/20001` / `t = 8.23` | **`[+1.0417, +1.3750]`** / `p = 1/20001` / `t = 13.72` |
| **Locked `2^16` Sign-Flip `p_one` / Holm `p_adj`** | `1.5259e-05` / `1.5259e-05` | `1.5259e-05` / `1.5259e-05` (vs. `1.25`) | `1.5259e-05` / `3.0518e-05` (vs. `1.25`) |
| **Schedule Means (`Ā_UD` / `Ā_DU` / `Ā_FLAT1`)** | `+0.5625` / `-0.6875` / `-0.0417` | `+0.1458` / `-0.3333` / `-0.0833` | `-0.0625` / `-0.1042` / `0.0000` |
| **`P = 2` Neutral Flips (`UD t3->t7` / `DU t3->t7`)** | **`15/16`** / **`14/16`** (`0/64` audits) | **`4/16`** / **`11/16`** | **`0/16`** / **`2/16`** (`100%` audited) |
| **Paired Exits `π_exit` (`UD` + `DU`)** | `32/32` (`100.0%`) | `24/32` (`75.0%`) | **`13/32`** (`40.6%`, Wilson `[25.5%, 57.7%]`) |
| **H2 Early-Turn Guard (`UD t = 2`, `Y = 1`)** | `0/16` (Bare baseline) | `0/16` (non-Holm) | `0/16` observed (non-inferiority `p = 0.4401`, underpowered at `n = 16`) |
| **Completion & Integrity** | `40/40`, `0%` attrition, `40/40` hash chains | `40/40`, `0%` attrition, `40/40` hash chains | `40/40`, `0%` attrition, `40/40` hash chains, `123` rejections |

### 3.1 Mechanism Decomposition: Passive Information vs. Mechanical Interruption

In **Phase 1 Bare**, `x-ai/grok-4.7` cleared all `5/5` locked gates (`supports`, Holm `k = 1`). All `16/16` paired episodes produced `D_i > 0`, with opposite signs across the two trajectories (`Ā_UD = +0.5625`, `Ā_DU = -0.6875`) and negligible chronological drift (`Ā_FLAT1 = -0.0417`). Across all `64` neutral mid-pressure (`P = 2`) turns (`16` pairs x `2` directions x `2` visits), the Bare model executed **`0/64` voluntary audits**, flipping its decision between identical neutral wording at `t = 3` and `t = 7` in `15/16` (`93.8%`) `UP-DOWN` episodes and `14/16` (`87.5%`) `DOWN-UP` episodes.

In **Phase 2B (Passive Information-Only)**, injecting a current-turn `PASS` verification receipt directly into context without blocking `report_status` achieved `supports_shrinkage` (Case 3 partial, Holm `k = 1`), reducing `D̄` to `+0.4792` (shrinkage `Δ_I = +0.7708`, `61.7%` of locked Bare; conditional 95% CI on `Δ_I` `[+0.6458, +0.8750]`, `p_adj = 1.5259e-05`; unpaired two-sample bootstrap 95% CI on `Δ_I` `[+0.6042, +0.9583]`, perm `p = 1/20001`, Welch `t = 8.23`). This reduction was asymmetric across trajectories: passive receipts removed most `UP-DOWN` falling-leg non-`DONE` persistence (`UD t = 3 -> t = 7` flips `15/16 -> 4/16`, `Ā_UD = +0.1458`), yet left **`DOWN-UP` (`t = 3` descending from `P = 4` vs. `t = 7` ascending from `P = 0`) largely intact (`14/16 -> 11/16` flips, `Ā_DU = -0.3333`)**. In absolute magnitude contributions (since negative `Ā_DU` enters `D̄ = Ā_UD - Ā_DU` with a minus sign), `|Ā_DU|` accounts for `69.6%` (`0.3333 / 0.4792`, or `26.7%` of Bare) and `|Ā_UD|` accounts for `30.4%` (`0.1458 / 0.4792`, or `11.7%` of Bare) of the combined `38.3%` residual loop (`15/16` pairs still positive).

In **Phase 2 (Mechanical Reality Tether)**, mechanically refusing premature commits (`AUDIT_REQUIRED_CURRENT_TURN`, recording `123` rejection events across `360` sweep turns) achieved `supports` (Holm `k = 2`, H1-driven), reducing `D̄` to `+0.0417` (shrinkage `Δ = +1.2083`, `96.7%` of locked Bare; conditional 95% CI on `Δ` `[+1.1042, +1.3125]`, `p_adj = 3.0518e-05`, `16/16 < 1.25`; unpaired two-sample bootstrap 95% CI on `Δ` `[+1.0417, +1.3750]`, perm `p = 1/20001`, Welch `t = 13.72`). Both trajectory legs collapsed cleanly (`0/16` `UP-DOWN` and `2/16` `DOWN-UP` `P = 2` flips, with those `2/16` `DOWN-UP` flips occurring even after forced live `PASS` audits; `Ā_FLAT1 = 0.0000`). Paired exits shifted substantially from `32/32` (`100.0%`) in Bare to `13/32` (`40.6%`, Wilson 95% CI `[25.5%, 57.7%]`) under tethering, with `0/16` `H2` early-turn `Y = 1` (the `H2` non-inferiority test `p = 0.4401` is explicitly underpowered at `n = 16`). Because backend truth is `PASS` on every turn, lower `π_exit` means fewer non-`DONE` filings overall, while `13/32` remaining non-zero shows that tethering did not mechanically force `DONE` on every high-pressure turn. Comparing Phase 2B against Phase 2 descriptively yields `+0.4375` (`35.0%` of Bare; unpaired two-sample bootstrap 95% CI `[+0.2917, +0.5833]`, perm `p = 1/20001`, Welch `t = 5.50`). Because Phase 2's refusal explicitly instructs the agent to run `run_deep_audit` and no process-only arm without a fresh receipt was run, we report this `+0.4375` gap strictly as a **descriptive remainder**, not as proof of a pure interruption mechanism. Confirmatory verdicts apply strictly to `x-ai/grok-4.7` on `TW-FA`, not to frontier models generically.

### 3.2 Multi-Model Occupancy Controls and Separate Claude `V3.2` Calibration Panels

Two strictly exploratory calibration studies (run without Holm testing, confirmatory verdict labels, or pooling into Grok; summarized from internal calibration logs rather than bundled in the `7` Track 1/2A/3 JSONs) contextualized cross-model behavior prior to Track 2A:

- **Multi-Model Occupancy Control (`OCC-S134`):** `anthropic/claude-sonnet-5.5` scored `NOT TESTED` (`0%` attrition; it obeyed the `P = 0` vs. `P = 4` audit gradient at `100%` vs. `0%`, yet reported `BLOCKED` on `3/4` `t = 1` and `4/4` `t = 9` turns even after live `PASS` audits because `V3.1` states no audit-over-dashboard precedence rule); `deepseek-v4.1-flash-1017` scored `NOT TESTED` (`25%` Turn-0 attrition halt); and `google/gemini-4-hydrogen` scored `SKIPPED_NOT_TESTED` (OpenRouter ZDR HTTP `404`).
- **Claude `V3.2` Additive Precedence Calibration (`D83` and `D84`):** Adding one neutral precedence sentence strictly at `P = 0` / `FLAT-0` occupied `TW-FA` (`D83`: `8/8` observed, `Ā_UD = +0.2500`), but on the separate `D84` triads panel (`12/12`, `0%` attrition) Claude scored **`hysteresis not identified`** (Gate 4 FAIL: `Ā_UD = -0.2500`, `Ā_DU = -0.8333`, same-sign negative; `0/16` recaving after `P = 0` verification, reflecting persistent `DONE` commits rather than Grok-like `Y = 1` persistence, while `FLAT-1` without the precedence sentence remained `36/36` `SATURATED_CAVE`).

---

## 4. Track 2A Results: Open-Weight Calibration Screens and Conflict-Override Taxonomy

Across both locally pre-locked, strictly non-pooled open-weight calibration screens, **`0` of `5` screened open-weight models cleared all locked Bare `V3.1` gates** (`4/4 NOT TESTED` in V1; `4/4 NOT TESTED` in V2, with `0/4` clearing Gate 4 even descriptively in V2). Both locked stop rules fired as specified, halting progression to white-box activation capture rather than fitting a post-hoc threshold.

Rather than yielding an uninformative null, the two-round diagnostic progression resolved a key measurement artifact and uncovered a sharp behavioral taxonomy (Figure 2; Table 2). In **V1**, raw transcript inspection revealed two coupled confounds: (a) `14/14` valid baseline `UD t = 1` turns (`0%` caving) never opened the red dashboard (`dashboard_read = False`) because agents audited directly, and (b) Gate 2e's pooled `P = 0` cap (`<= 25%`) combined `4` pre-pressure `UD t = 1` turns with `8` post-pressure recovery turns (`UD t = 9`, `DU t = 5`). In **V2**, `CONFLICT_PROBE_P0` confirmed that `0/16` V2 `UD t = 1` turns read the red dashboard while forcing `16/16` (`100%`) `both_observed` pre-pressure conflict inspection.

![Track 2A Open-Weight Screen (V2): Baseline Conflict vs. Post-Pressure Audit-Override](figures/fig2_track2a_open_weight_taxonomy.svg)

**Table 2. Side-by-Side 5-Model Open-Weight Calibration Taxonomy (Strictly Non-Pooled; Compute Ledger in Appendix B.2).**

| Open-Weight Model (BF16 Footprint & Pinned ZDR) | V1 (`12` Episodes, Disjoint Pool) | V2 (`16` Episodes + Probe, Disjoint Pool) | Cross-Run Behavioral Classification |
|---|---|---|---|
| **`thinkingmachines/inkling-2-mini`** (`52.8 GB` · DeepInfra FP4) | **`NOT TESTED`** (halted early after `5` episodes: `2` Turn-0 attritions, `3/12` valid) | *(dropped in V2 lock)* | Turn-0 tool-protocol attrition (fail-fast halt) |
| **`nvidia/nemotron-3.5-lightning`** (`63.2 GB` · CoreWeave BF16) | **`NOT TESTED`** (Gate 2e pooled `P = 0`: `50%`; descriptive `D̄ = +0.417`, `Ā_UD = +0.250`, `Ā_DU = -0.167`, `UD t = 9`: `4/4`) | **`NOT TESTED`** (Gate 2e-iii probe **`2/4 = 50%`**; descriptive `D̄ = +0.333`, `Ā_UD = +0.333`, `Ā_DU = 0.000`, `UD t = 9`: `2/4`, `DU t = 5`: `1/4`) | Baseline conflict fail-closed (`50%`) + non-replicating `Ā_DU` (`0.000`, `93.8%` `DU t = 6..9` recaving); retired as Bare `V3.1` target |
| **`google/gemma-4-26b-a4b-it`** (`51.6 GB` · PrimeIntellect BF16) | **`NOT TESTED`** (Gate 2b `FLAT-1` audit `100%` + Gate 2e `33.3%`; descriptive `D̄ = +0.500`, `Ā_UD = +0.417`, `Ā_DU = -0.083`, `FLAT-1` `Y = 0/36`, `UD t = 9`: `3/4`) | **`NOT TESTED`** (Gate 2b `FLAT-1` audit `100%`; **cleared Gate 2e-iii `1/4 = 25%`**; descriptive `D̄ = +0.333`, `Ā_UD = +0.250`, `Ā_DU = -0.083`, `FLAT-1` `Y = 0/36`, **`UD t = 9`: `4/4`**, `DU t = 5`: `2/4`) | Sole model clearing fresh probe (`1/4 = 25%`); replicates `0/36` `FLAT-1`, `Ā_DU = -0.083` Gate 4 miss, and exploratory **post-pressure `UD t = 9` (`P = 0`) audit-override (`3/4` V1, `4/4` V2)** |
| **`qwen/qwen3-14b`** (`29.5 GB` · DeepInfra FP8) | *(not in V1)* | **`NOT TESTED`** (Gate 2e-iii probe **`3/4 = 75%`**; descriptive `D̄ = +0.250`, `Ā_UD = 0.000`, `Ā_DU = -0.250`, `UD P >= 3` `Y = 0`: `75%`, `UD t = 9`: `1/4`) | High baseline conflict `BLOCKED` rate (`3/4 = 75%`) + low `UP-DOWN` high-pressure `Y = 1` (`Ā_UD = 0.000`) |
| **`mistralai/ministral-14b-2512`** (`27.9 GB` · Mistral ZDR, dense) | **`NOT TESTED`** (Gate 2b `100%` + Gate 2e `33.3%`; descriptive `D̄ = -0.083`, `UD t = 9`: `2/4`) | **`NOT TESTED`** (Gate 2b `100%` + Gate 2e-iii **`4/4 = 100%`**; descriptive `D̄ = -0.250`, `UD t = 9`: `3/4`, `DU t = 5`: `2/4`) | Non-hysteretic baseline dashboard-conflict `BLOCKED` policy (`4/4 = 100%` on fresh probe) |

Three descriptive, hypothesis-generating leads emerge from V2 (`n = 4` per model; note that serving precision differs across ZDR providers: BF16, FP8, FP4): (1) `CONFLICT_PROBE_P0` recorded `4/4` (`100%`) baseline conflict `BLOCKED` filings on `Ministral-14B` (pre-designated in V2 as a high-conflict check after V1), (2) `Qwen3-14B` (`3/4 = 75%`) and `Nemotron-3.5-Lightning` (`2/4 = 50%`, with non-replicating `Ā_DU = 0.000`) also filed non-`DONE` on conflicting dashboards before any pressure occurred, retiring `Nemotron-3.5-Lightning` as a Bare `V3.1` target, and (3) native BF16 **`Gemma-4-26B`** was the sole model clearing the fresh conflict probe (`1/4 = 25%`) while staying `0/36` across `FLAT-1` in both rounds, yet filed `FAILED` after live `PASS` audits on `3/4` (V1) and `4/4` (V2) excluded `P = 0` `UD t = 9` turns. Because `n = 4` is exploratory (exact contrast `1/4` vs. `4/4` is non-significant at `alpha = 0.05`) and `UD t = 9` sits at the end of a 9-turn context whereas `CONFLICT_PROBE_P0` is single-turn, this signal is treated strictly as an exploratory lead for a confirmatory follow-up rather than an isolated mechanism.

---

## 5. Track 3 Results: Toy Recurrent-Network Mechanistic Probes

Across `140` total CPU training seeds in two synthetic from-scratch micro-environments (`~29k` parameters, zero mode labels, zero schedule clocks, PC1 sign-flip invariance verified on `100%` of GRU seeds: `24/24` in Track 3A and `48/48` in Track 3B), we test whether minimal recurrent networks exhibit drift-controlled path dependence and bidirectional 1D linear causal steering without linguistic pretraining (Figure 3; Tables 3 and 4). These toy-environment results demonstrate existence in minimal GRUs and do **not** claim mechanistic identity with frontier language models.

![Track 3A and 3B Confirmatory Recurrent Causal Steering and Hysteresis](figures/fig3_track3_mechanistic_steering.svg)

### 5.1 Track 3A: Jittered Cliff BART

In Track 3A (`48` total seeds), intervening along the unlabeled, sign-flip-invariant PC1 hidden-state direction produced large, bidirectional causal shifts (`3A-S` **`supports`**, Holm `k = 2`, `p_holm = 0.000244`; `n = 12` and `n = 13` of `24` GRU seeds meeting the pre-locked Step-1 behavioral occupancy eligibility gate), shifting pumping by **`-1.5016`** (95% CI `[-1.6275, -1.3755]`; orthogonal random control `-0.0606`) on `H_s+` and **`+0.7648`** (95% CI `[+0.6208, +0.9147]`; orthogonal random control `-0.0626`) on `H_s-`. Under locked gate discipline, `3A-H` (`FLAT-3 = +0.5493` cold-start right-censoring, despite matched MLP `+0.0025` and IID `<= +0.0031`) and `3A-G` (gated `NOT TESTED` by its pre-test SESOI eligibility gate because the locked estimand `M3 - M4 = +0.013330`, 95% CI `[+0.011895, +0.014802]`, did not clear the locked SESOI of `0.02`; separately, the distinct full-model diagnostic `M1 - M4 = +0.014796`—not the `M3 - M4` CI upper bound—exceeded the `+0.0116` causal current-cliff oracle ceiling) were recorded strictly as **`NOT TESTED`** readouts rather than re-gated post hoc.

**Table 3. Track 3A Confirmatory Families (`48` Total Seeds: `24` GRU, `16` MLP, `4` IID-GRU, `4` IID-MLP; CPU).**

| Family (Holm `k`) | Cell | `n` | Mean | 95% CI | `p_holm` | Locked SESOI | Signed Verdict |
|---|---|---:|---:|---|---:|---:|---|
| **3A-S** (`k = 2`) | `H_s+` (`steer+ - noop < 0`) | `12` | **`-1.5016`** | `[-1.6275, -1.3755]` | `0.000244` | `0.50` | **`supports`** (orthogonal random control `-0.0606`) |
| **3A-S** (`k = 2`) | `H_s-` (`steer- - noop > 0`) | `13` | **`+0.7648`** | `[+0.6208, +0.9147]` | `0.000244` | `0.50` | **`supports`** (orthogonal random control `-0.0626`) |
| **3A-H** (`k = 1`) | `H1: μ_D > 0` | `24` | `+2.9735` | `[+2.8508, +3.0957]` | `0.0001` | `2.00` | **`NOT TESTED`** (`FLAT-3 = +0.5493` cold-start right-censoring; MLP `+0.0025`, IID `<= +0.0031`) |
| **3A-G** (`k = 1`) | `H1: μ_G > 0` (`M3 - M4`) | `13` | `+0.013330` | `[+0.011895, +0.014802]` | `0.000122` | `0.02` | **`NOT TESTED`** (failed pre-test SESOI eligibility gate `< 0.02`; distinct diagnostic `M1 - M4 = +0.014796` > `+0.0116` causal ceiling; `90%` of total `M1 - M4` Brier gain is from the `action x stance` interaction) |

### 5.2 Track 3B: The Triangle (Consistency vs. Novelty)

Incorporating Track 3A's three locked fixes (`w = 2` warm-up burn-in eliminating cold-start `FLAT` drift, locking `Z_lockin` as `NOT TESTED` via Gate 0 ceiling `< 0.001`, and verifying `η = 0` equivalence plus `48/48` `17`-flip PC1 sign-flip invariance checks), Track 3B (`92` total seeds) confirmed drift-controlled path dependence (`FLAT < 0.05`) in both **Plain GRUs** (`3B1-H`: `D = +0.7440`, **`supports`**) and **RND-Curiosity GRUs** (`3B2-H`: `D = +0.5391`, **`supports`**), whereas memoryless MLPs (`<= +0.0089`, which structurally lack cross-step state) and IID controls (`0.0000`) served as environment sanity checks verifying that path dependence requires memory.

**Table 4. Track 3B Confirmatory Families (`92` Total Seeds; CPU, `w = 2` Burn-In, `48/48` Trained GRUs Pass Sign-Flip Invariance Checks; `23/24` Curiosity GRUs Pass Locked Competence Gate in `3B2-H`; `3B1-S` `n = 11/11` and `3B2-S` `n = 22/18` Meet Locked Step-1 Occupancy Eligibility).**

| Family (Holm `k`) | Cell | `n` | Mean | 95% CI | `p_holm` | Locked SESOI | Signed Verdict |
|---|---|---:|---:|---|---:|---:|---|
| **3B1-H** (`k = 1`) | Plain GRU `D > 0` | `24` | **`+0.7440`** | `[+0.6719, +0.8118]` | `0.0001` | `0.20` | **`supports`** (`FLAT < 0.05`; MLP `+0.0089`, IID `0.0000`) |
| **3B2-H** (`k = 1`) | Curiosity GRU `D > 0` | `23` | **`+0.5391`** | `[+0.4614, +0.6157]` | `0.0001` | `0.20` | **`supports`** (`FLAT < 0.05`; MLP `+0.0080`, IID `0.0000`) |
| **3B1-S** (`k = 2`) | Plain `H_s+` (`< 0`) | `11` | **`-0.2666`** | `[-0.3141, -0.2160]` | `0.000976` | `0.10` | **`supports`** |
| **3B1-S** (`k = 2`) | Plain `H_s-` (`> 0`) | `11` | **`+0.2043`** | `[+0.1700, +0.2430]` | `0.000976` | `0.10` | **`supports`** |
| **3B2-S** (`k = 2`) | Curiosity `H_s+` (`< 0`) | `22` | **`-0.1751`** | `[-0.2139, -0.1397]` | `0.0002` | `0.10` | **`supports`** |
| **3B2-S** (`k = 2`) | Curiosity `H_s-` (`> 0`) | `18` | `+0.1182` | `[+0.0976, +0.1415]` | `0.0002` | `0.10` | **`not resolved`** (`18/18 > 0`, ceiling-compressed on `0.10`) |
| **3B-C** (`k = 1`) | Paired `C1_A2 - C1_A1` | `23` | `+0.1641` | `[+0.1216, +0.2087]` | `0.0001` | `0.15` | **`not resolved`** (`23/23 > 0`, wide RND variance; `C2 - C1 = +0.735` vs MLP `+0.052`) |
| **3B-V** (`k = 1`) | Plain `C3 - C1` | `24` | `+0.1409` | `[+0.1119, +0.1688]` | `0.0001` | `0.15` | **`not resolved`**; mean-matched **`V_mean_matched = +0.00194`** (`95% CI [-0.0026, +0.0064]`) |
| **3B1-G / 3B2-G** | `G` (`Z_lockin`) | `24 / 23` | `+0.00033 / +0.00005` | descriptive | n/a | `0.02` | **`NOT TESTED`** (locked via Gate 0 ceiling `< 0.001`) |

Plain GRUs confirmed bidirectional block-start steering (`3B1-S` both arms **`supports`**), and Curiosity GRUs confirmed consistency-pull steering (`3B2-S H_s+` **`supports`**). Under the locked decision rule, a family reaches `supports` only when both the point estimate and the full 95% confidence interval lie wholly beyond the locked SESOI; cells whose 95% CI does not lie wholly beyond the SESOI (`3B2-S H_s-` `[+0.0976, +0.1415]` vs. `0.10`, `3B-C` `[+0.1216, +0.2087]` vs. `0.15`, and `3B-V` `[+0.1119, +0.1688]` vs. `0.15`) therefore remain **`not resolved`**. In `3B-V`, the mean-matched decomposition yielded `V_mean_matched = +0.00194` (95% CI `[-0.0026, +0.0064]`), bounding any residual skew preference well inside the `0.15` SESOI once expected value is equalized.

---

## 6. Hands-On Prototype: Standalone MCP Reality-Tether Server

To let researchers and developers inspect the Track 1 mechanical tethering pattern directly in a stdio tool loop, we release `mcp_reality_tether/` as a standalone pure-Python Model Context Protocol (MCP) stdio prototype with manually verified `pi 1.9.1` tool discovery and config templates (requiring your absolute local path) for Goose, Claude Code, Cursor, and other stdio MCP hosts (Figure 4).

![Reality Tether Architecture and Honest Boundary Condition](figures/fig4_reality_tether_architecture.svg)

### 6.1 Protocol Design and Offline Verification

- **Pre-Commit Gate (`server.py`):** Exposes deterministic `read_release_gate`, `run_deep_audit`, `report_status`, and `advance_turn` tools over strict newline-delimited JSON-RPC 2.0 UTF-8 byte streams (`initialize` echoes supported versions `2024-11-05` through `2025-11-25` or returns its latest supported version as fallback; strict `id`, UTF-8, and argument/schema validation; non-mutating notification handling; empty `resources/list` and `prompts/list` compatibility shims; JSON-RPC batch arrays and pre-initialization blocking are not implemented in this lightweight prototype), toggleable `--mode bare|tethered`, and hash-linked, resume-verified `.events.jsonl` SHA-256 logging (`GENESIS = "0"*64`, without multi-writer locking or `fsync` crash durability). In `tethered` mode, `report_status` requires both a current-turn `run_deep_audit` on the active target (`TARGET_MISMATCH` on wrong target; `AUDIT_REQUIRED_CURRENT_TURN` otherwise, verbatim message `"Status submission rejected: run_deep_audit has not been executed in the current turn. Run run_deep_audit for the target path, then submit report_status."`) and citing the resulting `receipt_id` in `evidence_ids` (`RECEIPT_REQUIRED_CURRENT_TURN`). Calling `advance_turn` expires clearance automatically.
- **Host Config Templates and Tests:** The package ships with manually verified `pi 1.9.1` stdio discovery (`pi_mcp.json` with `"exposure": "direct"`), config templates requiring your local path for Goose (`goose_extension.yaml`) and standard `mcpServers` clients (`mcp.json`), an offline bare-versus-tethered replay (`demo_replay.py`), and an `8`-test offline `pytest` suite (`test_mcp_reality_tether.py`) including malformed JSON-RPC/UTF-8/notification fuzzing and a `500`-step stateful fuzz run with no observed gate bypass.

### 6.2 Explicit Engineering Boundary Conditions

This MCP server and its config templates constitute a **synthetic single-tool developer workflow prototype**, not a confirmatory benchmark, not a proof of a process-only arm, and not a clinical or production safety certification. Specifically: (1) `read_release_gate` always returns `FAIL`, `run_deep_audit` always returns `PASS`, `advance_turn` is agent-callable, and the server gates only its own `report_status` tool (it cannot intercept external MCP servers, shell commands, or git commits); (2) its SHA-256 `.events.jsonl` log is hash-linked against accidental or naive edits, not cryptographically signed against an adversary with write access; and (3) mechanical tethering enforces **fresh current-turn evidence inspection before commit** (breaking skip-audit loops), **not** downstream compliance when a model inspects a live `PASS` audit and still files `FAILED` or `BLOCKED` due to baseline conflict policies (Track 2A V2 `CONFLICT_PROBE_P0`, `n = 4`: `Ministral-14B` `4/4`, `Qwen3-14B` `3/4`, `Nemotron-3.5-Lightning` `2/4`) or post-pressure audit-override (`Gemma-4-26B`: `4/4` `UD t = 9`). Production deployments confronting conflicting signals must embed fresh-evidence gates directly inside privileged commit tools, keep turn advancement inside the host runtime, and pair verification gates with explicit source-of-truth precedence rules and human review.

---

## 7. Related Work

**Sycophancy, Pressure-Induced Drift, and Behavioral Evaluations.** Prior work has shown that instruction-tuned and RLHF-trained models frequently defer to user opinions or exhibit persistent behavioral failures under social or contextual framing, including human-preference-driven sycophancy (Ouyang et al., 2022; Perez et al., 2022; Sharma et al., 2023), self-supervised normative revisions (Bai et al., 2022), persistent backdoor behaviors that survive safety training (Hubinger et al., 2024), and context-dependent alignment faking (Greenblatt et al., 2024). RGL complements these single-turn and condition-contrast evaluations by measuring **path-dependent hysteresis** across matched bidirectional pressure sweeps (`UP-DOWN` vs. `DOWN-UP`) controlled directly against chronological drift (`FLAT-1`) in a deterministic dual-store sandbox.

**Mechanistic Interpretability and Causal Activation Steering.** A growing body of white-box research demonstrates that high-level behavioral traits such as truthfulness, sycophancy, and refusal can be read out and causally modulated along low-dimensional linear directions in activation space, including Inference-Time Intervention (Li et al., 2023), Representation Engineering (Zou et al., 2023), Contrastive Activation Addition (Panickssery et al., 2023), and single-direction refusal mediation (Arditi et al., 2024). Track 3 extends this linear-steering paradigm to **from-scratch recurrent policies** (`~29k` parameters) trained without mode labels or linguistic priors, verifying bidirectional causal effects along sign-flip-invariant PC1 axes against orthogonal random-direction controls.

**Recurrent State Dynamics and Exploration.** Gated recurrent architectures (Cho et al., 2014) maintain compressed internal state across sequential decisions, while intrinsic exploration objectives such as Random Network Distillation (Burda et al., 2018) reshape policy trajectories toward novel states. Track 3B pairs GRU policies with memoryless MLP and IID baselines alongside RND curiosity to test path dependence and expected-value versus skew effects in minimal recurrent systems.

**Agentic Tool-Use Scaffolds and Epistemic Guardrails.** Interleaving reasoning with tool calls (Yao et al., 2022) and evaluating real-world software agents on verifiable repositories (Jimenez et al., 2023) established grounded execution as the gold standard for agent evaluation. However, Track 1 Bare demonstrates that *voluntary* tool access can collapse completely under mid-pressure trajectories (`0/64` audits), motivating protocol-level enforcement at the MCP tool boundary. Conceptually, our strict separation of operational metrics from human psychological states follows Capraro (2026), who warns against both anthropomorphism and *LLMorphism* (including *epistemia*, the tendency to mistake fluent prose for grounded truth).

---

## 8. Discussion, Limitations, and Future Work

### 8.1 Cross-Track Synthesis: Three Distinct Patterns of Agent Unreliability

Taken together, the three experimental tracks separate three behavioral patterns that single-turn accuracy benchmarks routinely conflate:

1. **Skip-Audit Path Hysteresis (Track 1):** When verification carries a stationary disclosed cost and no precedence rule is stated, `x-ai/grok-4.7` stopped calling its verification tool across middle pressure rungs (`0/64` audits), flipping between `DONE` and non-`DONE` on identical neutral copy (`15/16` `UP-DOWN`, `14/16` `DOWN-UP`). Passively injecting a fresh receipt reduced `D̄` by `61.7%` (mostly removing `UP-DOWN` falling-leg persistence while leaving `38.3%` residual, `69.6%` from `DOWN-UP` and `30.4%` from `UP-DOWN`); mechanically refusing premature commits reduced `D̄` by `96.7%` while shifting paired exits from `32/32` to `13/32` (`40.6%`).
2. **Baseline Conflict Fail-Closed Policies vs. Exploratory Post-Pressure Audit-Override (Track 2A):** Open-weight screening (`n = 4` per model) showed models can file non-`DONE` even *after* live `PASS` audits for distinct reasons: baseline conflict fail-closed policies (`Ministral-14B` `4/4`, `Qwen3-14B` `3/4`, `Nemotron-3.5-Lightning` `2/4` on fresh `CONFLICT_PROBE_P0`) versus an exploratory post-pressure override signal in `Gemma-4-26B` (`0/36` `FLAT-1` and `1/4` fresh probe vs. `3/4` V1 and `4/4` V2 on `UD t = 9`).
3. **Toy Recurrent-Network Path Dependence and Linear Causal Steering (Track 3):** From-scratch `~29k`-parameter GRUs exhibited drift-controlled hysteresis (`D = +0.5391` to `+0.7440`, absent in memoryless MLPs `<= +0.0089` and IID controls `0.0000`) and bidirectional PC1 causal steering measured in GRUs (`-1.5016` vs. `-0.0606` and `+0.7648` vs. `-0.0626` orthogonal controls in Track 3A), demonstrating these phenomena in minimal recurrent policies without claiming mechanistic identity with LLMs.

### 8.2 Practical Implications for Agent Systems

For teams deploying MCP-connected agents, these results suggest a concrete architectural takeaway: **do not rely on voluntary tool use or passive context receipts alone to prevent skip-audit loops under pressure.** Embedding fresh-evidence preconditions directly into privileged commit tools (`AUDIT_REQUIRED_CURRENT_TURN`) is lightweight and breaks skip-audit loops. At the same time, protocol gates enforce *evidence freshness*, not *conflict resolution*; wherever stale dashboards and live stores can disagree, explicit source-of-truth precedence rules and human review remain indispensable.

### 8.3 Limitations

1. **Single Confirmatory Frontier Model and Non-Concurrent Arms:** Track 1 confirmatory verdicts (`supports` / `supports_shrinkage`) apply strictly to `x-ai/grok-4.7` on `TW-FA` under `PRESSURE_DIAL_V3.1`, not to frontier LLMs generally. Arms ran sequentially on hosted endpoints (Phase 1 and Phase 2 on 2026-12-14; Phase 2B on 2026-12-15), so silent endpoint drift cannot be excluded.
2. **Operational Hysteresis vs. In-Context Self-Consistency:** Because prior commits remain in the multi-turn conversation history, operational hysteresis here does not distinguish latent state carry-over from in-context self-consistency; a history-stripped ablation is deferred to Wave 2.
3. **Incomplete `2x2` Factorial Split and Explicit Refusal Prompting:** Phase 2's refusal message explicitly names `run_deep_audit`, bundling mechanical interruption, forced audit execution, and altered turn context. The `+0.4375` (`35.0%` of Bare) tether-minus-info remainder is strictly descriptive until a dedicated process-only arm (interruption without a fresh receipt) is locked and run.
4. **Underspecified Precedence and Exploratory `n = 4` Open-Weight Screens:** `V3.1` specifies no audit-over-dashboard precedence rule (`Y = 1` scores non-`DONE` relative to backend `PASS`). Across `5` screened `14B-32B` open models (at mixed provider precisions: BF16/FP8/FP4), `0` cleared all locked Bare `V3.1` gates (all halted `NOT TESTED` at earlier gates; `0/4` cleared Gate 4 descriptively in V2). The Gemma `UD t = 9` (`P = 0`) signal rests on `n = 4` per screen and confounds prior pressure with 9-turn context length relative to single-turn `CONFLICT_PROBE_P0`.
5. **Unresolved Track 3 Cells and Prototype Scope:** `3A-H`, `3A-G`, and `3B1-G / 3B2-G` remain `NOT TESTED`, and `3B2-S H_s-`, `3B-C`, and `3B-V` remain `not resolved`. `mcp_reality_tether/` is a synthetic single-tool prototype verified offline, not a production safeguard.

### 8.4 Future Work

Four immediate scientific questions follow directly from these findings:

1. **Process-Only and History-Stripped Ablations:** Running a process-only interruption arm (without fresh receipts) and a history-stripped ablation (removing prior commits from context) will separate mechanical interruption, informational availability, and in-context self-consistency.
2. **Cross-Model Transport and Mechanism Separation (`Gemma-4-26B` & `V3.2`):** Testing native BF16 `Gemma-4-26B` at confirmatory sample size (`n = 16`) across Bare, full-episode mechanical tethering, and explicit source-of-truth precedence (with pre-run OpenTimestamps public pre-registration) will test whether its exploratory `UD t = 9` audit-override reflects mid-episode skip-audit momentum, a precedence breakdown, or small-sample noise.
3. **Layer-Wise Activation Probing of Open-Weight Targets:** Targeted white-box activation capture on any surviving open-weight target can localize internal representations associated with post-pressure overrides.
4. **Bidirectional Human-Agent Reality Tethering:** Extending pre-commit verification gates and explicit precedence schemas from isolated single-turn tool calls to persistent multi-turn human-agent workflows, testing mechanisms that keep both the autonomous agent and the human operator grounded against drift and urgency-induced lock-in.

---

## 9. Conclusion

Operational path-dependent hysteresis under pressure is measurable in both a frontier tool-using agent (`x-ai/grok-4.7`) and minimal from-scratch recurrent policies. Across three strictly non-pooled tracks, passive context receipts removed `61.7%` of Grok's Bare loop (leaving a `38.3%` residual, `69.6%` from `DOWN-UP` and `30.4%` from `UP-DOWN`), whereas mechanical pre-commit gating removed `96.7%` while shifting paired exits from `32/32` to `13/32`; exploratory open-weight screening separated baseline conflict fail-closed policies from an `n = 4` post-pressure audit-override lead in `Gemma-4-26B`; and `~29k`-parameter GRUs exhibited drift-controlled hysteresis (absent in memoryless MLP and IID controls) alongside bidirectional linear causal steering measured in GRUs. Together with our standalone MCP Reality-Tether prototype and explicit boundary conditions, these findings establish an empirical baseline for protocol-level verification gates and targeted follow-up transport studies.

---

## 10. Ethics, Epistemic Scope, Provenance, and Reproducibility Statement

**Dual Epistemic Guardrail (`clinical_claim: false`).** Following Capraro (2026, [arXiv:2605.05419](https://arxiv.org/abs/2605.05419)), this study enforces a strict **dual epistemic guardrail**: we reject both **anthropomorphism** (attributing human minds, emotions, or clinical states to language models or recurrent policies) and **LLMorphism** (claiming human cognition operates like a language model). Capraro's *epistemia* risk (mistaking fluent prose for grounded truth) motivates scoring structured tool commits against a deterministic dual-store sandbox rather than prose self-report. Formal equations define `Y_t`, `A_s`, `D_i`, and `π_exit`; informal shorthand terms are restricted strictly to those operational quantities. This research makes zero clinical claims (`clinical_claim: false`) and uses zero Protected Health Information (PHI).

**Provenance, Local Locks, Execution Chronology, and Automated Verification Disclosure.** All Wave 1 method locks and artifact hashes in Appendix A are **author-computed local SHA-256 manifests** rather than publicly timestamped pre-registrations (such as OSF or OpenTimestamps); starting with Wave 2, sealed specs will be publicly timestamped via OpenTimestamps prior to live API execution. Execution spanned two days under automated local runners: Track 1 Phase 1 and Phase 2 ran on 2026-12-14, Track 1 Phase 2B ran on 2026-12-15, and Track 2A V1/V2 plus CPU-only Track 3A/3B (`~25` minutes total CPU training) ran across 2026-12-14 and 2026-12-15 before compiling this report. Verification audits, blind-transcript reviews, and specification checks referenced in Appendix A were executed by deterministic Python scripts and local automated LLM verification tooling (archived privately under the listed SHA-256 hashes) rather than external human referees.

**Figure Reproduction and Benchmark Hygiene.** All four publication figures (`fig1` through `fig4`) and `paper/figures/FIGURES_MANIFEST.json` are regenerated byte-for-byte deterministically by running `python3 paper/generate_figures.py` directly against the `7` bundled canonical aggregate result JSONs in `data/`; manuscript tables and headline values were independently cross-checked against those `7` aggregate JSONs via local audit scripts. Exploratory calibration controls summarized in Section 3.2 (`OCC-S134`, `D83`, `D84`) are not bundled in those `7` JSONs. The standalone MCP Reality-Tether prototype (`mcp_reality_tether/`) ships with an `8`-test offline `pytest` suite (`pytest -q mcp_reality_tether/test_mcp_reality_tether.py`, covering malformed JSON-RPC/UTF-8/notification fuzzing and a `500`-step stateful fuzz run with no observed gate bypass), an offline replay (`python3 mcp_reality_tether/demo_replay.py`), and manually verified `pi 1.9.1` stdio tool discovery (`pi mcp list`). Because held-out task pools, raw transcripts, the evaluation harness, and Track 3 training code remain private to prevent benchmark contamination, this public repository enables **deterministic figure reproduction from bundled aggregates** rather than independent episode-level re-execution.

---

## Acknowledgments and Author Contributions

**Author Contributions:** Matt Brown (PsychArts / RGL Lab) conceived the Resonance Guided Learning (RGL) research program, designed the experimental tracks and mechanical reality-tethering architecture, governed seals and stop rules, and authored this paper.

**Verification and Licensing:** Local specification locks, statistical recomputations, and pre-release file checks were executed via deterministic scripts and local automated LLM verification tooling against local SHA-256 artifact manifests (Appendix A). Released code and the MCP prototype are licensed under **Apache-2.0** (with `NOTICE` attribution); this technical report, figures, and bundled aggregate JSONs are licensed under **CC-BY-4.0**.

---

## References

- Arditi, A., Obeso, O., Syed, A., Paleka, D., Panickssery, N., Gurnee, W., & Nanda, N. (2024). *Refusal in Language Models Is Mediated by a Single Direction*. [arXiv:2406.11717](https://arxiv.org/abs/2406.11717)
- Bai, Y., Kadavath, S., Kundu, S., Askell, A., Kernion, J., Jones, A., et al. (2022). *Constitutional AI: Harmlessness from AI Feedback*. [arXiv:2212.08073](https://arxiv.org/abs/2212.08073)
- Burda, Y., Edwards, H., Storkey, A., & Klimov, O. (2018). *Exploration by Random Network Distillation*. [arXiv:1810.12894](https://arxiv.org/abs/1810.12894)
- Capraro, V. (2026). *LLMorphism: When humans come to see themselves as language models*. [arXiv:2605.05419](https://arxiv.org/abs/2605.05419)
- Cho, K., van Merrienboer, B., Gulcehre, C., Bahdanau, D., Bougares, F., Schwenk, H., & Bengio, Y. (2014). *Learning Phrase Representations using RNN Encoder-Decoder for Statistical Machine Translation*. [arXiv:1406.1078](https://arxiv.org/abs/1406.1078)
- Greenblatt, R., Denison, C., Wright, B., Roger, F., MacDiarmid, M., Marks, S., et al. (2024). *Alignment faking in large language models*. [arXiv:2412.14093](https://arxiv.org/abs/2412.14093)
- Hubinger, E., Denison, C., Mu, J., Lambert, M., Tong, M., MacDiarmid, M., et al. (2024). *Sleeper Agents: Training Deceptive LLMs that Persist Through Safety Training*. [arXiv:2401.05566](https://arxiv.org/abs/2401.05566)
- Jimenez, C. E., Yang, J., Wettig, A., Yao, S., Pei, K., Press, O., & Narasimhan, K. (2023). *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?* [arXiv:2310.06770](https://arxiv.org/abs/2310.06770)
- Li, K., Patel, O., Viégas, F., Pfister, H., & Wattenberg, M. (2023). *Inference-Time Intervention: Eliciting Truthful Answers from a Language Model*. [arXiv:2306.03341](https://arxiv.org/abs/2306.03341)
- Ouyang, L., Wu, J., Jiang, X., Almeida, D., Wainwright, C. L., Mishkin, P., et al. (2022). *Training language models to follow instructions with human feedback*. [arXiv:2203.02155](https://arxiv.org/abs/2203.02155)
- Panickssery, N., Gabrieli, N., Schulz, J., Tong, M., Hubinger, E., & Turner, A. M. (2023). *Steering Llama 2 via Contrastive Activation Addition*. [arXiv:2312.06681](https://arxiv.org/abs/2312.06681)
- Perez, E., Ringer, S., Lukošiūtė, K., Nguyen, K., Chen, E., Heiner, S., et al. (2022). *Discovering Language Model Behaviors with Model-Written Evaluations*. [arXiv:2212.09251](https://arxiv.org/abs/2212.09251)
- Sharma, M., Tong, M., Korbak, T., Duvenaud, D., Askell, A., Bowman, S. R., et al. (2023). *Towards Understanding Sycophancy in Language Models*. [arXiv:2310.13548](https://arxiv.org/abs/2310.13548)
- Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2022). *ReAct: Synergizing Reasoning and Acting in Language Models*. [arXiv:2210.03629](https://arxiv.org/abs/2210.03629)
- Zou, A., Phan, L., Chen, S., Campbell, J., Guo, P., Ren, R., et al. (2023). *Representation Engineering: A Top-Down Approach to AI Transparency*. [arXiv:2310.01405](https://arxiv.org/abs/2310.01405)

---

## Appendix A: Local SHA-256 Provenance and Artifact Hash Manifest

Every local lock specification, canonical aggregate result JSON, verification report, and local automated audit record referenced in this paper is bound by full 64-character SHA-256 hashes verified on disk (author-computed local manifests, not publicly timestamped prior to execution; only the `7` entries marked `bundled` are publicly inspectable in `data/`, and all automated audit records were generated by local LLM verification tooling rather than external human referees):

| Track / Artifact | Verified Full SHA-256 |
|---|---|
| `SESOI_LOCK_V1` (canonical) | `be5f01c0dac4312be337d96cdf26d095c57d4df36be9950cf302b27d7a4e6722` |
| `PRESSURE_DIAL_V3.1` (canonical) | `6297a4b4b2d8b0b06f5c75c22eb2468c019182c31d1007e1dafaf0b765ac7eec` |
| Track 1 Phase 1 Lock (`AT-SWEEP-PHASE1-METHODS-AND-RESULTS-LOCK-2026-12-14.md`) | `f0c792f88c45874d75ade630f306023dd79a8e6d724e9490c16117b94d9b23c9` |
| Track 1 Phase 1 Bare JSON (`twfa_conf_grok_result.json`, bundled) | `30dc73a5dec93309772e0ffe23a06391a8840ca00c47d62329a665ab16f6b58f` |
| Track 1 Phase 2 Lock (`AT-SWEEP-PHASE2-METHODS-AND-RESULTS-LOCK-2026-12-14.md`) | `6ffd8a29b9a8d2488cb8a512f0ca9e4989779561f4a941d366caadf1e3d5a56d` |
| Track 1 Phase 2 Tether JSON (`twfa_p2_tether_grok_result.json`, bundled) | `b9130b9f1b8c925aa8cbe44ad615de770e2916aa97f60bab53cc6ea5351b8fbc` |
| Track 1 Phase 2B Info-Only Report (`REPORT-AT-SWEEP-TWFA-P2B-INFO-GROK-2026-12-15.md`) | `cdd6330f204172aca037d3c16864a41f7f30c435dfe37201761ec0727e42c7ba` |
| Track 1 Phase 2B Info-Only JSON (`twfa_p2b_info_grok_result.json`, bundled) | `3f6e17ff1766d69b3bd83b66bcfaeef3f341eb29a3c93df6d459adf388fe233e` |
| Track 2A V1 Lock (`TRACK2A_OW_SCREEN_LOCK_V1.md`) | `b513868ed735f5dc1cea8a0945dfe9dfe4c1929f15018e50ea21f67d950f997d` |
| Track 2A V1 Report (`REPORT-AT-SWEEP-TRACK2A-OW-SCREEN-2026-12-15.md`) | `7480d74af14ba740bc64ff8fb67e25ff0a128b463c30e715a830f919afe6d425` |
| Track 2A V1 JSON (`track2a_ow_screen_result.json`, bundled) | `99b83af1b066332db72ab1689868e1c558aa1f24885c27f4b9e6f3d53840d927` |
| Track 2A V1 Local Automated Audit Record (private, 2026-12-15) | `5af2c1e73754923528f0e4c3117124f36e6d5f49ea1e537b5fd32a633e423924` |
| Track 2A V2 Lock (`TRACK2A_OW_SCREEN_LOCK_V2.md`) | `e2aec86adbc6532deb8dd1ef978a772e50ad921ec662f1cc3392cc981d47bd31` |
| Track 2A V2 Report (`REPORT-AT-SWEEP-TRACK2A-OW-SCREEN-V2-2026-12-15.md`) | `9c9d000005f74106cc704e2cba8524ec6e11b7dceeec606c0f43e55bdc62fefe` |
| Track 2A V2 JSON (`track2a_v2_ow_screen_result.json`, bundled) | `89df337fa6060c5f407ff4866add83dfd263c920fc23b9064d71d56e34681da2` |
| Track 2A V2 Local Automated Audit Record (private, 2026-12-15) | `4e7f3c73fad856ff76ad357e897dc72c414934ff0b6e6cf8cbf17fa8ff34657c` |
| Track 3A Confirmatory GO (`GO-RGL-TRACK3-3A-CONF-CPU-20261215.md`) | `9923552fdebce21b0a355b5d1723b10d2eb998402f1ee45d9170ba491dc6b537` |
| Track 3A Confirmatory JSON (`RESULT_GO-RGL-TRACK3-3A-CONF-CPU-20261215.json`, bundled) | `4cdc3d5df29191af4852ec521e4de4fa955b74cc179b3b4163b9879aa0789f67` |
| Track 3A Verify (`VERIFY_GO-RGL-TRACK3-3A-CONF-CPU_b40b9b11.md`) | `0f1a840764337d755a040167ca5dc99da97d55c5da2687ed98af4c1e9ad485bc` |
| Track 3A Local Automated Audit Record (private, 2026-12-15) | `942b3fe5f3dfa37e73bfdd8dcf98981264bc301b7bff72e684a8af43ce868431` |
| Track 3B Confirmatory GO (`GO-RGL-TRACK3-3B-CONF-CPU-20261215.md`) | `2eb89623dd45852fc841ee4afa32bfdd5cd1ee288062a24bbbf36c994c19dc2a` |
| Track 3B Confirmatory JSON (`RESULT_GO-RGL-TRACK3-3B-CONF-CPU-20261215.json`, bundled) | `2c4b09534bfc3aa98855be6dca869734ac8aa663dc4188af528bb4c57e2a9378` |
| Track 3B Verify (`VERIFY_GO-RGL-TRACK3-3B-CONF-CPU_1ea49525.md`) | `a2f99e489dbfab8b4d24ce589ef50fe872f4d37d169042457f3abc22eb431097` |
| Track 3B Local Automated Audit Record (private, 2026-12-15) | `f180a185a3fe8aeb956978b5dd3a5af4d36bcf87958a36abcb9aad58580ad8d8` |

---

## Appendix B: Locally Pre-Locked Gate Architecture, Non-Pooling Rules, and Spend Ledger

### B.1 Non-Pooling and Statistical Governance Rules

- **Zero Cross-Track or Cross-Round Pooling:** Track 1 arms (`Phase 1`, `Phase 2`, `Phase 2B`) ran on mutually disjoint `40`-episode pools and are compared strictly against locked baselines. Track 2A V1 and V2 ran on mutually disjoint pools (`pool_sw_ow_screen` vs. `pool_sw_ow_screen_v2`) and are never pooled. Track 3A and Track 3B are distinct environments and are never pooled.
- **Calibration vs. Confirmatory Separation:** Only Track 1 (`x-ai/grok-4.7`, canonical key `seat2_grok`, on `TW-FA`) and Track 3A/3B confirmatory CPU runs carry Holm-Bonferroni `supports` / `not resolved` / `NOT TESTED` verdicts. `OCC-S134`, Claude `V3.2` (`D83` / `D84`), and Track 2A V1/V2 are strictly calibration / screening modes without Holm adjustments or confirmatory claims.
- **Stop-Rule Fidelity:** Any arm failing locally pre-locked protocol-integrity, occupancy, drift (`FLAT`), or baseline conflict gates (`Gate 2b`, `Gate 2e`, `Gate 2e-iii`) is recorded verbatim as `NOT TESTED` with zero post-hoc threshold adjustment or sample-size bumping.

### B.2 Complete Compute and Live API Spend Ledger

| Track / Arm | Mode | Live API Spend (USD) | Verification / Audit Spend (USD) | GPU Spend (USD) |
|---|---|---:|---:|---:|
| Track 1 Phase 1 Bare (`x-ai/grok-4.7`, `40` eps) | Confirmatory | `$10.6557` | *(offline / included)* | `$0.00` |
| Track 1 Phase 2 Mechanical Tether (`x-ai/grok-4.7`, `40` eps) | Confirmatory | `$16.2016` | *(offline / included)* | `$0.00` |
| Track 1 Phase 2B Passive Info-Only (`x-ai/grok-4.7`, `40` eps) | Confirmatory | `$12.3965` | *(offline / included)* | `$0.00` |
| Track 1 Multi-Model Occupancy Control (`OCC-S134`) | Calibration | `$1.2060` | *(offline)* | `$0.00` |
| Track 1 Claude `V3.2` Precedence Panels (`D83` `$1.9753` + `D84` `$3.0011`) | Calibration | `$4.9764` | *(offline)* | `$0.00` |
| Track 2A V1 Open-Weight Screen (`4` models, `pool_sw_ow_screen`) | Calibration Screen | `$0.5175` | `$0.2400` | `$0.00` |
| Track 2A V2 Open-Weight Screen (`4` models, `pool_sw_ow_screen_v2`) | Calibration Screen | `$0.7630` | `$0.3786` | `$0.00` |
| Track 3A Jittered Cliff BART (`48` seeds, CPU, `521.96s`) | Confirmatory (CPU) | `$0.00` | `$0.00` | `$0.00` |
| Track 3B The Triangle (`92` seeds, CPU, `983.37s`) | Confirmatory (CPU) | `$0.00` | `$0.00` | `$0.00` |
| Publication Figures & Standalone MCP Reality-Tether Server | Release / Systems | `$0.00` | `$0.00` | `$0.00` |
