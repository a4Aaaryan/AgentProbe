"""Reproducibility metadata, not a guarantee of hosted-model determinism."""

import hashlib
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path


def fingerprint(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def source_metadata():
    root = Path(__file__).resolve().parents[1]
    files = sorted((root / "agentprobe").rglob("*.py"))
    code_hash = fingerprint({str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    revision = os.environ.get("AGENTPROBE_SOURCE_REVISION") or None
    if revision == "unknown":
        revision = None
    dirty = None
    if not (root / ".git").exists():
        for candidate in (Path.cwd(), *Path.cwd().parents):
            if (candidate / ".git").exists() and (candidate / "agentprobe").is_dir():
                candidate_files = sorted((candidate / "agentprobe").rglob("*.py"))
                candidate_hash = fingerprint({str(p.relative_to(candidate)): hashlib.sha256(p.read_bytes()).hexdigest()
                                              for p in candidate_files})
                if candidate_hash == code_hash:
                    root = candidate
                break
    if revision is None and (root / ".git").exists():
        try:
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True,
                                               stderr=subprocess.DEVNULL, timeout=5).strip()
            dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=root,
                                                 text=True, stderr=subprocess.DEVNULL, timeout=5).strip())
        except (OSError, subprocess.SubprocessError):
            revision = None
    return {"source_revision": revision, "source_dirty": dirty, "source_code_sha256": code_hash}


def execution_metadata(case, adapter, config):
    supplied = config.metadata.get("provenance", {})
    supplied = supplied if isinstance(supplied, dict) else {}
    case_hash = fingerprint(case.model_dump(mode="json"))
    adapter_details = adapter.execution_metadata() if hasattr(adapter, "execution_metadata") else {
        "agent_variant": type(adapter).__name__, "prompt_version": None, "prompt_sha256": None,
    }
    return {**supplied, **source_metadata(), **adapter_details,
            "case_fingerprint": case_hash,
            "dataset_fingerprint": supplied.get("dataset_fingerprint", fingerprint([case.model_dump(mode="json")])),
            "dataset_fingerprint_scope": supplied.get("dataset_fingerprint_scope", "single_case"),
            "provider": config.provider, "model": config.model,
            "seed_scope": "adapter_reset_and_core_randomness; hosted_responses_not_guaranteed"}
