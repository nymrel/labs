"""Reproducible open-science verification tests across all six lanes, CLI, and release hygiene."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from nymrel_labs import cli
from nymrel_labs.core import LANES, SCHEMA, canonical, load_json, verify_report
from nymrel_labs.ledger import read_events

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", "build", "dist", "runs", ".venv"}

DIGEST_SALT = "nymrel-labs:v1:"
TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
RESTRICTED_IDENTIFIER_DIGESTS = frozenset(
    {
        "031143a2c22707f592b77bdfb242b7e6c674965cb9ac96f08923e4b5668f6f8a",
        "0602fe6e0bebd26074a9c96e42591c85de4a31e12b5121d1661120b82273b831",
        "0909af40e62029b4a6a4859a76c21726d9c3aeba2b38e87f694d1d6db39ef8a1",
        "0a8e15379f58154dd18c4110d68f5bccd2f46ae76594c9a3537fdc51869bc8e0",
        "1a30d8e5bd7d011e6acba9757fd677b43eead7c46c902a8f4878a436acc874db",
        "25437a5e8c27082d3a58674744042a9e9fabbcc17a1b70bf783629ea02f56c3b",
        "2ea8c1643e5c9ca565d498de92eb9e80232244b9c5e25921e2e73e3c2d979522",
        "3eaf24f98324c263cea6a0bb674bd752c4f5b6eb8ea1fdd748e72201fd7297a8",
        "45b1979eba3a882d66b0f3efa95dc18a7aade6c5d87ba9d066d41e9eb88d7d43",
        "493a86eabdc3ce7209570b26db85a24a71bf94a3c7872ddc9d2da217ab72600c",
        "546140e9a9bc31399d496f185dc30b4261b883873b3c83edfa40db0c66379c37",
        "586902d18aaa355b3da39de029e156750a280313abd8d89953017a76fefb1d48",
        "589671ebe6cb25fba5e9c04137823831c5c6e02763cd0f2c57c05e92e4da537f",
        "673e10ece60dc307be98de69737e7aea8f6ba3d5eadbffda6e5619f930c24f69",
        "6e90257973d6bf869203b0f731249a799556be8800561901308d2d69942c68e3",
        "8b2f54ed9d5601ffa055efc3faab826f78e6102fcac5367923fbefbce803fcda",
        "95c74fbb7a62f16e4c81dc398f0276ad000c91498c4c4fc54c77d32d085f61e3",
        "98fc0c93f7b4a28f6de4c43e875a07a1f60204ec2321a6dfe062bf8725293b66",
        "b06a832b2fe82a88efa7847db528b0cea1073f2f69a61fa5b5d78d312086bdbb",
        "b28acb054aac8cf82d3f28b2fc8acf0a72b25e2c8399a62c258459ebec68e728",
        "c336db5cbb56a02be9e1504aa69373d4c1682b28903ac31adf3a684205a871b3",
        "c57f654cb92c648e83437a95ef00a95beaee352c19d5bff9dae0aba7a2c43a17",
        "de805aca382972b99c3bed0f01c5ed70c8515fa8b50245564d83b5fc3d494d58",
        "e712415679fcb5539e405f0321d6a4fb296c952dec786b3e65413e64e084c844",
        "f1cfe439ae0dc1381c3853ddd7342b433afbea5fcd5886199b98b1eef316c6b1",
        "fab41c7281586222f63f42d66dfd985ee9198c999fe9c1e98ec17a114e0169fe",
    }
)

STRUCTURAL_LEAK_PATTERNS = [
    ("windows_home_path", re.compile(r"[A-Za-z]:\\+Users\\+[^\\\s\"'`<>|]+", re.IGNORECASE)),
    ("windows_home_fwd", re.compile(r"[A-Za-z]:/Users/[^/\s\"'`<>|]+", re.IGNORECASE)),
    ("macos_home_path", re.compile(r"(?:^|[\s\"'`(=\[])/Users/[A-Za-z0-9._-]+")),
    ("linux_home_path", re.compile(r"(?:^|[\s\"'`(=\[])/home/[A-Za-z0-9._-]+")),
    (
        "private_infra_host",
        re.compile(
            r"(?<![.\w-])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:workers\.dev|pages\.dev|supabase\.co|vercel\.app|netlify\.app|neon\.tech|upstash\.io|r2\.dev|internal|local|lan|corp|home\.arpa)\b",
            re.IGNORECASE,
        ),
    ),
    ("stripe_secret", re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("openai_secret", re.compile(r"\bsk-proj-[A-Za-z0-9_-]{16,}\b")),
    ("anthropic_secret", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("private_key_pem", re.compile("-----" + "BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    (
        "credentialed_url",
        re.compile(
            r"\b(?:https?|postgres(?:ql)?|mysql|mongodb(?:\+srv)?|rediss?)://[^/\s@\"'`]+:[^/\s@\"'`]+@(?!example\.(?:com|org|net|test|invalid)\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "hardcoded_auth_header",
        re.compile(
            r"\b(?:authorization|proxy-authorization)\s*:\s*(?:bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,}",
            re.IGNORECASE,
        ),
    ),
]


def _lf_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _lf_sha256(path: Path) -> str:
    return hashlib.sha256(_lf_bytes(path)).hexdigest()


def _git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def _repo_files() -> list[Path]:
    return sorted(
        p
        for p in ROOT.rglob("*")
        if p.is_file()
        and not any(part in SKIP_DIRS or part.endswith(".egg-info") for part in p.parts)
    )


def _token_candidates(line: str) -> set[str]:
    candidates: set[str] = set()
    for match in TOKEN_RE.finditer(line):
        tok = match.group(0).lower()
        candidates.add(tok)
        if "-" in tok or "_" in tok:
            parts = re.split(r"[-_]", tok)
            for part in parts:
                if len(part) >= 5:
                    candidates.add(part)
            for span in (2, 3):
                for i in range(len(parts) - span + 1):
                    chunk = parts[i : i + span]
                    candidates.add("-".join(chunk))
                    candidates.add("_".join(chunk))
    return candidates


def _scan_text_for_leaks(
    text: str,
    rel: str,
    digests: frozenset[str] = RESTRICTED_IDENTIFIER_DIGESTS,
) -> list[str]:
    """Scan text for structural leaks and salted digest hits without echoing matched content."""
    hits: list[str] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        for label, pat in STRUCTURAL_LEAK_PATTERNS:
            if pat.search(line):
                hits.append(f"[{label}] {rel}:{idx}")
        for cand in _token_candidates(line):
            if hashlib.sha256((DIGEST_SALT + cand).encode("utf-8")).hexdigest() in digests:
                hits.append(f"[restricted_identifier_digest] {rel}:{idx}")
                break
    return hits


class OpenScienceVerificationTests(TestCase):
    def test_demo_replay_all_six_lanes_deterministic_and_verified(self):
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)]),
        }
        expected_kinds = {
            "sky": ("synthetic", "synthetic"),
            "earth": ("public_observed", "open"),
            "materials": ("public_metadata", "open"),
            "biodiversity": ("public_observed", "open"),
            "connections": ("public_metadata", "open"),
            "history": ("public_metadata", "open"),
        }
        ext_resource_re = re.compile(
            r"<(?:script|link|img|iframe|audio|video|source)\b[^>]+(?:src|href)\s*=\s*['\"]\s*https?://",
            re.IGNORECASE,
        )

        with TemporaryDirectory() as tmp:
            out_a = Path(tmp) / "replay-a"
            out_b = Path(tmp) / "replay-b"
            for out_dir in (out_a, out_b):
                proc = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "demo.py"), "--output-dir", str(out_dir)],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"demo.py failed: {proc.stderr}")

            for lane in LANES:
                raw_a = (out_a / f"{lane}.json").read_bytes()
                raw_b = (out_b / f"{lane}.json").read_bytes()
                self.assertEqual(raw_a, raw_b, f"{lane} replay output was not deterministic")

                report = load_json(out_a / f"{lane}.json")
                self.assertTrue(verify_report(report), f"{lane} report failed digest verification")
                self.assertTrue(report["review_required"])
                obs_kind, redist = expected_kinds[lane]
                self.assertEqual(report["observation_kind"], obs_kind)
                self.assertEqual(report["source"]["redistribution"], redist)

                for cand in report["candidates"]:
                    self.assertEqual(cand["status"], "candidate_unreviewed")
                    self.assertTrue(0.0 <= cand["score"] <= 1.0 and math.isfinite(cand["score"]))
                    self.assertTrue(cand["reasons"])
                    self.assertTrue(cand["evidence"])
                    self.assertTrue(cand["limitations"])

            html_a = (out_a / "workbench.html").read_text(encoding="utf-8")
            html_b = (out_b / "workbench.html").read_text(encoding="utf-8")
            self.assertEqual(html_a, html_b)
            self.assertIn("default-src 'none'", html_a)
            self.assertIn("Candidate rankings, not discoveries.", html_a)
            self.assertIsNone(ext_resource_re.search(html_a))
            for lane in LANES:
                self.assertIn(f'id="{lane}"', html_a)

    def test_cli_end_to_end_analyze_verify_review_ledger_and_workbench(self):
        def _row(i: int, flux: float) -> dict:
            return {
                "r:diaObjectId": "100000000000000001",
                "r:diaSourceId": str(200000000000000000 + i + 1),
                "r:midpointMjdTai": 62000 + i,
                "r:band": "r",
                "r:psfFlux": flux,
                "r:psfFluxErr": 2.0,
                "r:glint_trail": False,
            }

        envelope = {
            "schema": SCHEMA,
            "lane": "sky",
            "observation_kind": "synthetic",
            "source": {
                "name": "Synthetic CLI Verification Fixture",
                "url": "https://example.org/fictional-cli",
                "accessed_at": "2026-12-31T00:00:00Z",
                "redistribution": "synthetic",
                "rights_note": "Fictional software verification fixture only; no sky observation.",
            },
            "records": [_row(i, 100.0) for i in range(8)] + [_row(8, 165.0), _row(9, 175.0)],
        }

        def run_cli(argv: list[str]) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(argv)
            return code, out.getvalue(), err.getvalue()

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_path = root / "sample.json"
            report_path = root / "report.json"
            ledger_path = root / "reviews.jsonl"
            html_path = root / "workbench.html"
            sample_path.write_bytes(canonical(envelope) + b"\n")

            code, out, err = run_cli(["analyze", "sky", str(sample_path), "--output", str(report_path)])
            self.assertEqual(code, 0, err)
            self.assertIn("unreviewed candidates", out)

            code, out, err = run_cli(["verify", str(report_path)])
            self.assertEqual(code, 0, err)
            self.assertIn("Report digest verified", out)

            report = load_json(report_path)
            self.assertEqual(len(report["candidates"]), 1)
            cid = report["candidates"][0]["candidate_id"]

            code, _, err = run_cli(
                [
                    "review",
                    str(report_path),
                    cid,
                    "--ledger",
                    str(ledger_path),
                    "--reviewer",
                    "open-reviewer-1",
                    "--disposition",
                    "needs_more_evidence",
                    "--note",
                    "Compare against an independent survey epoch.",
                ]
            )
            self.assertEqual(code, 0, err)

            code, _, err = run_cli(
                [
                    "review",
                    str(report_path),
                    cid,
                    "--ledger",
                    str(ledger_path),
                    "--reviewer",
                    "open-reviewer-2",
                    "--disposition",
                    "independent_reproduction",
                    "--note",
                    "Reproduced identical candidate digest locally.",
                ]
            )
            self.assertEqual(code, 0, err)

            code, out, err = run_cli(["ledger-verify", str(ledger_path)])
            self.assertEqual(code, 0, err)
            self.assertIn("2 hash-linked review events", out)
            events = read_events(ledger_path, missing_ok=False)
            self.assertEqual(len(events), 2)
            self.assertTrue(all(ev["identity_verified"] is False for ev in events))

            code, _, err = run_cli(["workbench", str(report_path), "--output", str(html_path)])
            self.assertEqual(code, 0, err)
            self.assertIn("default-src 'none'", html_path.read_text(encoding="utf-8"))

            tampered_report = root / "tampered.json"
            bad = json.loads(report_path.read_text(encoding="utf-8"))
            bad["candidates"][0]["score"] = 0.01
            tampered_report.write_text(json.dumps(bad), encoding="utf-8")
            code, _, _ = run_cli(["verify", str(tampered_report)])
            self.assertEqual(code, 2)

            ledger_path.write_text(
                ledger_path.read_text(encoding="utf-8").replace("independent survey", "altered survey"),
                encoding="utf-8",
            )
            code, _, _ = run_cli(["ledger-verify", str(ledger_path)])
            self.assertEqual(code, 2)

    def test_frozen_rubin_proxy_benchmark_hashes_and_honest_abstention(self):
        sky_dir = ROOT / "lanes" / "sky"
        manifest = load_json(sky_dir / "benchmark_manifest_proxy.json")
        result = load_json(sky_dir / "benchmark_result_proxy.json")
        replay = load_json(sky_dir / "rubin_public_replay.json")
        receipt = load_json(sky_dir / "rubin_public_example.json.receipt.json")

        self.assertEqual(manifest["ranker_sha256"], _lf_sha256(sky_dir / "lane.py"))
        self.assertEqual(result["manifest_sha256"], _lf_sha256(sky_dir / "benchmark_manifest_proxy.json"))
        self.assertEqual(result["scientific_status"], "broker_tag_positive_recovery_proxy_only")
        self.assertEqual(result["counts"]["positive_abstain"], 3)
        self.assertEqual(result["counts"]["tp"], 0)
        self.assertEqual(result["counts"]["fp"], 0)
        self.assertIsNone(result["metrics"]["precision_on_labeled_flags"]["estimate"])
        self.assertIsNone(result["metrics"]["false_positive_rate_conditional_on_scorable"]["estimate"])
        self.assertEqual(replay["input_sha256"], receipt["sha256"])

        for excluded in (
            "rubin_public_example.json",
            "benchmark_tag_snapshot.local.json",
            "benchmark_observations.local",
            "benchmark_label_receipts.json",
        ):
            self.assertFalse(
                (sky_dir / excluded).exists(),
                f"Excluded raw broker snapshot must not be distributed: lanes/sky/{excluded}",
            )

    def test_all_six_lanes_have_strict_source_configs_and_docs(self):
        config_names = ("sources.json", "source.json", "source-config.json", "source_config.json")
        for lane in LANES:
            lane_dir = ROOT / "lanes" / lane
            self.assertTrue((lane_dir / "lane.py").is_file(), f"Missing lane.py for {lane}")
            self.assertTrue((lane_dir / "README.md").is_file(), f"Missing README.md for {lane}")
            configs = [lane_dir / name for name in config_names if (lane_dir / name).is_file()]
            self.assertTrue(configs, f"Missing source configuration JSON for {lane}")
            for cfg in configs:
                parsed = load_json(cfg)
                self.assertIsInstance(parsed, dict)
                self.assertTrue(parsed, f"Empty source config: {cfg}")

    def test_license_and_release_manifest_integrity(self):
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(license_text.startswith("MIT License"))
        for doc in (
            "THIRD_PARTY_NOTICES.md",
            "docs/DATA_RIGHTS.md",
            "docs/RESEARCH_PROTOCOL.md",
            "docs/INITIAL_RESULTS.md",
            "docs/ROADMAP.md",
        ):
            self.assertTrue((ROOT / doc).read_text(encoding="utf-8").strip(), f"Empty doc: {doc}")

        manifest = load_json(ROOT / "RELEASE_MANIFEST.json")
        self.assertEqual(manifest["schema"], 1)
        entries = {entry["path"]: entry for entry in manifest["files"]}
        self.assertEqual(len(entries), len(manifest["files"]), "Duplicate path in RELEASE_MANIFEST.json")

        for rel, entry in entries.items():
            target = ROOT / rel
            self.assertTrue(target.is_file(), f"Manifest path missing: {rel}")
            raw_lf = _lf_bytes(target)
            self.assertEqual(len(raw_lf), entry["bytes"], f"Byte length drift in {rel}")
            self.assertEqual(hashlib.sha256(raw_lf).hexdigest(), entry["sha256"], f"SHA-256 drift in {rel}")
            self.assertEqual(_git_blob_sha1(raw_lf), entry["git_blob_sha"], f"Git blob SHA drift in {rel}")

        actual_paths = {
            p.relative_to(ROOT).as_posix()
            for p in _repo_files()
            if p.relative_to(ROOT).as_posix() != "RELEASE_MANIFEST.json"
        }
        self.assertEqual(actual_paths, set(entries), "RELEASE_MANIFEST.json file list drifted from repository")

    def test_public_repo_zero_private_leak_hygiene(self):
        hits: list[str] = []
        for path in _repo_files():
            rel = path.relative_to(ROOT).as_posix()
            text = path.read_text(encoding="utf-8", errors="ignore")
            hits.extend(_scan_text_for_leaks(text, rel))
        self.assertEqual(hits, [], f"Private leak pattern detected: {hits}")

    def test_hygiene_scanner_catches_synthetic_leaks_without_echoing_input(self):
        synthetic_slug = "fictional-restricted-slug"
        synthetic_digest = hashlib.sha256((DIGEST_SALT + synthetic_slug).encode("utf-8")).hexdigest()
        digests = RESTRICTED_IDENTIFIER_DIGESTS | {synthetic_digest}

        samples = [
            ("windows_home_path", "C:" + chr(92) + "Users" + chr(92) + "fictional-dev" + chr(92) + "repo", "fictional-dev"),
            ("windows_home_fwd", "C:" + "/Users/" + "fictional-dev/repo", "fictional-dev"),
            ("macos_home_path", "/" + "Users" + "/fictional-mac/project", "fictional-mac"),
            ("linux_home_path", "/" + "home" + "/fictional-lin/project", "fictional-lin"),
            ("private_infra_host", "https://" + ".".join(["demo-app", "workers", "dev"]) + "/api", "demo-app"),
            ("private_infra_host", "https://" + ".".join(["demo1234", "supabase", "co"]) + "/rest/v1", "demo1234"),
            ("stripe_secret", "sk_" + "live_" + ("a" * 24), "a" * 24),
            ("github_token", "ghp_" + ("9" * 36), "9" * 36),
            ("google_api_key", "AI" + "za" + ("B" * 35), "B" * 35),
            ("aws_access_key", "AK" + "IA" + "0123456789ABCDEF", "0123456789ABCDEF"),
            ("private_key_pem", "-----" + "BEGIN RSA " + "PRIVATE KEY-----", "PRIVATE KEY"),
            ("credentialed_url", "https://" + "deploy" + ":" + "topsecret99" + "@git.acme.test/repo", "topsecret99"),
            ("hardcoded_auth_header", " ".join(["Authorization:", "Bearer", "fictional-secret-99"]), "fictional-secret-99"),
            ("restricted_identifier_digest", f"prefix/{synthetic_slug}/suffix", synthetic_slug),
        ]

        for expected_label, sample, secret_fragment in samples:
            hits = _scan_text_for_leaks(sample, "synthetic/example.txt", digests=digests)
            self.assertIn(f"[{expected_label}] synthetic/example.txt:1", hits)
            for hit in hits:
                self.assertNotIn(secret_fragment, hit, f"Finding echoed sensitive fragment for {expected_label}")

        self.assertEqual(
            _scan_text_for_leaks("https://github.com/nymrel/labs\nMIT License\n", "README.md", digests=digests),
            [],
        )

    def test_ci_workflow_hardening_and_zero_echo_contract(self):
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        lines = workflow.splitlines()

        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertNotRegex(workflow, r"(?m)^\s*(?:contents|packages|id-token|actions|pull-requests|issues)\s*:\s*write\b")
        self.assertNotIn("pull_request_target", workflow)
        self.assertNotRegex(workflow, r"\bsecrets\.[A-Za-z0-9_]+\b")
        self.assertNotIn("line.strip()", workflow, "CI hygiene log must never echo raw matched line text")

        uses_lines = [line.split("#", 1)[0].strip() for line in lines if re.match(r"^\s*(?:-\s*)?uses:\s*", line)]
        self.assertGreaterEqual(len(uses_lines), 4)
        for line in uses_lines:
            ref = line.split("uses:", 1)[1].strip().strip("'\"")
            self.assertRegex(ref, r"@[0-9a-f]{40}$", f"Workflow action must be SHA-pinned: {ref}")

        checkout_indices = [i for i, line in enumerate(lines) if "uses: actions/checkout@" in line]
        self.assertEqual(len(checkout_indices), 2)
        for idx in checkout_indices:
            window = "\n".join(lines[idx : idx + 4])
            self.assertIn("persist-credentials: false", window)

        self.assertGreaterEqual(len(re.findall(r"(?m)^\s+timeout-minutes:\s*[1-9]\d*\b", workflow)), 2)

        ci_digests = frozenset(re.findall(r'"([0-9a-f]{64})"', workflow))
        self.assertEqual(
            ci_digests,
            RESTRICTED_IDENTIFIER_DIGESTS,
            "Salted identifier digest set in .github/workflows/ci.yml must match tests/test_open_science_verification.py",
        )
