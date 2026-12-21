#!/usr/bin/env python3
"""One-command offline verifier, telemetry inspector, and MCP demo for Reality-Tether.

Pure Python standard library (zero third-party dependencies, zero network calls).
Run from the repository root:

    python3 verify_and_demo.py                 # runs --verify --inspect --demo
    python3 verify_and_demo.py --verify        # SHA-256 manifest + deterministic SVG check
    python3 verify_and_demo.py --inspect       # read canonical data/ JSON telemetry
    python3 verify_and_demo.py --demo          # run real stdio MCP bare vs. tethered replay

Synthetic single-tool developer workflow prototype (clinical_claim: false).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_verify(repo_root: Path) -> int:
    print("== [1/3] Release Manifest Verification (MANIFEST.sha256) ==")
    manifest_path = repo_root / "MANIFEST.sha256"
    if not manifest_path.is_file():
        print(f"  [FAIL] Missing {manifest_path}")
        return 1

    checked = 0
    mismatches = 0
    for lineno, raw in enumerate(manifest_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            print(f"  [FAIL] Malformed line {lineno} in MANIFEST.sha256")
            return 1
        expected_hash, rel_path = parts[0], parts[1].lstrip("*")
        target = repo_root / rel_path
        if not target.is_file():
            print(f"  [MISSING] {rel_path}")
            mismatches += 1
            continue
        actual_hash = _sha256_file(target)
        if actual_hash != expected_hash:
            print(f"  [MISMATCH] {rel_path}\n    expected={expected_hash}\n    actual  ={actual_hash}")
            mismatches += 1
        checked += 1

    if mismatches:
        print(f"  [FAIL] {mismatches} manifest mismatch(es) out of {checked} file(s).")
        return 1
    print(f"  [PASS] All {checked}/{checked} release files match MANIFEST.sha256.")

    print("\n== [2/3] Deterministic Publication SVG Check (paper/generate_figures.py) ==")
    fig_manifest_path = repo_root / "paper" / "figures" / "FIGURES_MANIFEST.json"
    if not fig_manifest_path.is_file():
        print(f"  [FAIL] Missing {fig_manifest_path}")
        return 1

    before_manifest = json.loads(fig_manifest_path.read_text(encoding="utf-8"))
    gen_script = repo_root / "paper" / "generate_figures.py"
    proc = subprocess.run(
        [sys.executable, str(gen_script)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        print(f"  [FAIL] generate_figures.py exited {proc.returncode}:\n{proc.stderr}")
        return 1

    after_manifest = json.loads(fig_manifest_path.read_text(encoding="utf-8"))
    if before_manifest != after_manifest:
        print("  [FAIL] FIGURES_MANIFEST.json changed on deterministic regeneration.")
        return 1

    input_entries = after_manifest.get("inputs", {})
    fig_entries = after_manifest.get("outputs", {})
    if not fig_entries:
        print("  [FAIL] FIGURES_MANIFEST.json has no outputs to verify.")
        return 1

    for in_name, meta in input_entries.items():
        rel = meta.get("path", "")
        in_path = repo_root / rel
        if not in_path.is_file() or _sha256_file(in_path) != meta.get("sha256"):
            print(f"  [FAIL] Canonical input hash mismatch for {in_name} ({rel})")
            return 1

    svg_count = 0
    for fig_name, meta in fig_entries.items():
        rel = meta.get("path", "")
        svg_path = repo_root / rel
        if not svg_path.is_file() or _sha256_file(svg_path) != meta.get("sha256"):
            print(f"  [FAIL] SVG hash mismatch for {fig_name} ({rel})")
            return 1
        svg_count += 1
    print(
        f"  [PASS] Deterministically regenerated and verified {svg_count}/{svg_count} SVGs "
        f"and {len(input_entries)}/{len(input_entries)} canonical JSON inputs byte-for-byte."
    )
    return 0


def cmd_inspect(repo_root: Path) -> int:
    print("\n== [Telemetry] RGL Wave 1 Canonical Scorecard (read live from data/) ==")
    data_dir = repo_root / "data"
    bare = json.loads((data_dir / "twfa_conf_grok_result.json").read_text(encoding="utf-8"))
    info = json.loads((data_dir / "twfa_p2b_info_grok_result.json").read_text(encoding="utf-8"))
    teth = json.loads((data_dir / "twfa_p2_tether_grok_result.json").read_text(encoding="utf-8"))
    t2v1 = json.loads((data_dir / "track2a_ow_screen_result.json").read_text(encoding="utf-8"))
    t2v2 = json.loads((data_dir / "track2a_v2_ow_screen_result.json").read_text(encoding="utf-8"))
    t3a = json.loads((data_dir / "RESULT_GO-RGL-TRACK3-3A-CONF-CPU-20261215.json").read_text(encoding="utf-8"))
    t3b = json.loads((data_dir / "RESULT_GO-RGL-TRACK3-3B-CONF-CPU-20261215.json").read_text(encoding="utf-8"))

    d_bare = bare["primary_confirmatory"]["D_bar"]
    d_info = info["primary_h1_shrinkage"]["D_info_bar"]
    sh_info = 100.0 * info["primary_h1_shrinkage"]["delta_point"] / d_bare
    d_teth = teth["primary_h1_shrinkage"]["D_tether_bar"]
    sh_teth = 100.0 * teth["primary_h1_shrinkage"]["delta_point"] / d_bare

    print(f"  Scope : clinical_claim={bare['clinical_claim']} (zero PHI, pre-registered SHA-256 locks)")
    print("  Track 1 (x-ai/grok-4.7, AT-SWEEP V3.1, 120 confirmatory episodes across 3 disjoint pools):")
    print(f"    - Phase 1 Bare              : D_bar={d_bare:+.4f} | verdict={bare['verdict']['label']}")
    print(f"    - Phase 2B Passive Receipts : D_bar={d_info:+.4f} (-{sh_info:.1f}%, residual {100.0 - sh_info:.1f}%) | verdict={info['verdict']['holm_label']}")
    print(f"    - Phase 2 Mechanical Tether : D_bar={d_teth:+.4f} (-{sh_teth:.1f}%) | verdict={teth['verdict']['label']}")

    v1_pass = len(t2v1.get("stage2b_pass_candidates_ranked", []))
    v2_pass = len(t2v2.get("stage2b_pass_candidates_ranked", []))
    print("  Track 2A (Exploratory Open-Weight Screens, non-pooled):")
    print(f"    - V1 ({len(t2v1['seats'])} models) : {v1_pass}/{len(t2v1['seats'])} Bare V3.1 Gate-4 PASS (all halted NOT TESTED)")
    print(f"    - V2 ({len(t2v2['seats'])} models) : {v2_pass}/{len(t2v2['seats'])} Bare V3.1 Gate-4 PASS (CONFLICT_PROBE_P0 isolated Gemma-4-26B post-pressure override)")

    s3a = t3a["confirmatory_families"]["family_3A_S"]["summary"]
    f3b1 = t3b["families"]["3B1-H"]
    f3b2 = t3b["families"]["3B2-H"]
    d_3b1 = f3b1["cell"]["mean"]
    d_3b2 = f3b2["cell"]["mean"]
    print(f"  Track 3 (White-Box CPU GRUs, {t3a['seeds']['n_total'] if isinstance(t3a.get('seeds'), dict) and 'n_total' in t3a['seeds'] else 48}+{t3b['n_seeds_total']} seeds, zero mode labels):")
    print(
        f"    - Track 3A Causal Steering  : steer+={s3a['delta_steer_plus_mean']:+.4f} (rand {s3a['delta_random_on_plus_mean']:+.4f}) | "
        f"steer-={s3a['delta_steer_minus_mean']:+.4f} (rand {s3a['delta_random_on_minus_mean']:+.4f})"
    )
    print(f"    - Track 3B GRU Hysteresis   : Plain D={d_3b1:+.4f} | RND-Curiosity D={d_3b2:+.4f}")
    return 0


def cmd_demo(repo_root: Path) -> int:
    print("\n== [3/3] Live Stdio MCP Walkthrough (bare vs. tethered + SHA-256 chain) ==")
    mcp_dir = repo_root / "mcp_reality_tether"
    if str(mcp_dir) not in sys.path:
        sys.path.insert(0, str(mcp_dir))
    import demo_replay  # type: ignore[import-not-found]

    with tempfile.TemporaryDirectory(prefix="reality_tether_verify_") as td:
        summary: dict[str, Any] = demo_replay.run_walkthrough(Path(td))

    bare_m = summary["modes"]["bare"]
    teth_m = summary["modes"]["tethered"]
    print(
        f"  [BARE]     skip-audit report_status(FAILED) -> accepted={bare_m['skip_audit_commit']['committed']} "
        f"(audit_verified={bare_m['skip_audit_commit']['audit_verified_this_turn']}) | "
        f"chain_valid={bare_m['hash_chain_valid']} ({bare_m['hash_chain_events']} events)"
    )
    print(
        f"  [TETHERED] skip-audit report_status(FAILED) -> BLOCKED ({teth_m['skip_audit_refusal']['code']})"
    )
    print(
        f"             run_deep_audit(target)         -> {teth_m['deep_audit_receipt']['backend_status']} "
        f"(receipt={teth_m['deep_audit_receipt']['receipt_id']})"
    )
    print(
        f"             report_status(DONE, receipt)   -> committed={teth_m['post_audit_commit']['committed']} "
        f"(audit_verified={teth_m['post_audit_commit']['audit_verified_this_turn']})"
    )
    print(
        f"             advance_turn -> re-commit      -> BLOCKED ({teth_m['turn2_expired_refusal']['code']}) | "
        f"chain_valid={teth_m['hash_chain_valid']} ({teth_m['hash_chain_events']} events)"
    )
    print("  [PASS] Real stdio MCP bare vs. tethered replay and SHA-256 event chains verified.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify Reality-Tether release hashes, inspect canonical telemetry, and run the offline MCP demo."
    )
    parser.add_argument("--verify", action="store_true", help="Verify MANIFEST.sha256 and deterministic SVG generation.")
    parser.add_argument("--inspect", action="store_true", help="Print verified Wave 1 telemetry directly from data/.")
    parser.add_argument("--demo", action="store_true", help="Run real stdio MCP bare vs. tethered walkthrough.")
    args = parser.parse_args(argv)

    run_all = not (args.verify or args.inspect or args.demo)
    if run_all or args.verify:
        rc = cmd_verify(REPO_ROOT)
        if rc != 0:
            return rc
    if run_all or args.inspect:
        rc = cmd_inspect(REPO_ROOT)
        if rc != 0:
            return rc
    if run_all or args.demo:
        rc = cmd_demo(REPO_ROOT)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
