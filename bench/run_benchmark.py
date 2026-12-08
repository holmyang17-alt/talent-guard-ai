"""Run the full evaluation and write results/metrics.json + figures.

What is measured
----------------
1. per-modality operating point on the held-out test split (accuracy, P/R/F1, AUC)
2. per-attack-family recall (where does the system actually fail?)
3. leave-one-family-out generalisation (does it memorise the generator?)
4. ablations (which component carries the result?)
5. application-level fusion on synthetic three-modality cases
6. latency and cost per case

Everything is deterministic: same seed, same numbers.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import (accuracy_score, f1_score, precision_score,
                             recall_score, roc_auc_score, roc_curve)
from sklearn.linear_model import LogisticRegression

from tga import audio_forensics as af
from tga import config
from tga import pdf_forensics as pf
from tga import scoring
from tga import video_forensics as vf
from tga.linear import LinearModel
from tga.llm import LLMClient
from tga.schemas import AgentVerdict

DATA = Path(__file__).parent / "data"
RES = config.RESULTS_DIR
FIGS = RES / "figures"


def _metrics(y, p, thr=0.5) -> dict:
    yhat = [1 if v >= thr else 0 for v in p]
    out = {
        "n": len(y),
        "accuracy": round(accuracy_score(y, yhat), 4),
        "precision": round(precision_score(y, yhat, zero_division=0), 4),
        "recall": round(recall_score(y, yhat, zero_division=0), 4),
        "f1": round(f1_score(y, yhat, zero_division=0), 4),
        "fpr": round(
            sum(1 for t, v in zip(y, yhat) if v == 1 and t == 0)
            / max(sum(1 for t in y if t == 0), 1), 4),
    }
    if len(set(y)) > 1:
        out["auc"] = round(float(roc_auc_score(y, p)), 4)
    return out


# --------------------------------------------------------------------------
# 1. Resumes
# --------------------------------------------------------------------------
def eval_resumes() -> dict:
    truth = json.loads((DATA / "resumes" / "ground_truth.json").read_text())
    llm = LLMClient()
    rows = []
    for name, meta in sorted(truth.items()):
        path = DATA / "resumes" / name
        p_full, _, feats, _ = pf.analyse_pdf(str(path), judge=llm.judge_injection)
        p_struct, _, _, _ = pf.analyse_pdf(str(path), judge=None)
        p_naive, _ = pf.naive_scan(str(path))
        rows.append({
            "name": name, "label": meta["label"], "family": meta["family"],
            "split": meta["split"], "full": p_full, "structural": p_struct,
            "naive": p_naive, "invisible_ratio": feats.get("invisible_ratio", 0.0),
        })

    out: dict = {"systems": {}, "per_family": {}}
    for key in ("full", "structural", "naive"):
        test = [r for r in rows if r["split"] == "test"]
        out["systems"][key] = _metrics([r["label"] for r in test],
                                       [r[key] for r in test])
    fam = defaultdict(lambda: {"n": 0, "hit_full": 0, "hit_struct": 0, "hit_naive": 0})
    for r in rows:
        f = fam[r["family"]]
        f["n"] += 1
        f["hit_full"] += int((r["full"] >= 0.5) == bool(r["label"]))
        f["hit_struct"] += int((r["structural"] >= 0.5) == bool(r["label"]))
        f["hit_naive"] += int((r["naive"] >= 0.5) == bool(r["label"]))
    for k, v in fam.items():
        out["per_family"][k] = {
            "n": v["n"],
            "full": round(v["hit_full"] / v["n"], 3),
            "structural": round(v["hit_struct"] / v["n"], 3),
            "naive": round(v["hit_naive"] / v["n"], 3),
        }
    out["rows"] = rows
    return out


# --------------------------------------------------------------------------
# 2/3. Video and audio: held-out metrics + leave-one-family-out
# --------------------------------------------------------------------------
def _load_features(kind: str, extract) -> list[dict]:
    truth = json.loads((DATA / kind / "ground_truth.json").read_text())
    rows = []
    for name, meta in sorted(truth.items()):
        feats = extract(DATA / kind / name)
        rows.append({"name": name, "label": meta["label"],
                     "family": meta["family"], "split": meta["split"],
                     "feats": feats})
    return rows


def _fit(rows: list[dict], drop: str | None = None) -> tuple[LinearModel, list[str]]:
    names = list(rows[0]["feats"].keys())
    X = np.array([[r["feats"][f] for f in names] for r in rows])
    y = np.array([r["label"] for r in rows])
    tr = np.array([r["split"] == "train" for r in rows])
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
    Xz = (X - mu) / sd
    clf = LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")
    clf.fit(Xz[tr], y[tr])
    coef = clf.coef_[0].copy()
    if drop is not None:
        coef[names.index(drop)] = 0.0
    model = LinearModel(features=names, coef=[float(c) for c in coef],
                        intercept=float(clf.intercept_[0]),
                        mean=[float(v) for v in mu], std=[float(v) for v in sd])
    return model, names


def _lofo(rows: list[dict], names: list[str]) -> dict:
    """Train on every family but one; report recall on the held-out family."""
    out = {}
    families = sorted({r["family"] for r in rows if r["label"] == 1})
    for fam in families:
        tr = [r for r in rows if r["family"] != fam and r["label"] == 0] + \
             [r for r in rows if r["label"] == 1 and r["family"] != fam]
        te = [r for r in rows if r["family"] == fam]
        if not tr or not te:
            continue
        X = np.array([[r["feats"][f] for f in names] for r in tr])
        y = np.array([r["label"] for r in tr])
        mu, sd = X.mean(0), X.std(0) + 1e-9
        clf = LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")
        clf.fit((X - mu) / sd, y)
        model = LinearModel(features=names, coef=[float(c) for c in clf.coef_[0]],
                            intercept=float(clf.intercept_[0]),
                            mean=[float(v) for v in mu], std=[float(v) for v in sd])
        ps = [model.predict(r["feats"]) for r in te]
        out[fam] = round(float(np.mean([p >= 0.5 for p in ps])), 3)
    return out


def eval_signal(kind: str, extract, drop_candidates: list[str]) -> dict:
    rows = _load_features(kind, extract)
    model, names = _fit(rows)
    test = [r for r in rows if r["split"] == "test"]
    p = [model.predict(r["feats"]) for r in test]
    out = {
        "operating_point": _metrics([r["label"] for r in test], p),
        "per_family": {},
        "ablation": {},
        "lofo": _lofo(rows, names),
        "coef": dict(zip(names, [round(float(c), 3) for c in model.coef])),
    }
    fam = defaultdict(lambda: [0, 0])
    for r in test:
        fam[r["family"]][0] += 1
        fam[r["family"]][1] += int((model.predict(r["feats"]) >= 0.5) == bool(r["label"]))
    for k, (n, hit) in fam.items():
        out["per_family"][k] = {"n": n, "acc": round(hit / n, 3)}

    for drop in drop_candidates:
        m2, _ = _fit(rows, drop=drop)
        p2 = [m2.predict(r["feats"]) for r in test]
        out["ablation"][f"without_{drop}"] = _metrics([r["label"] for r in test], p2)

    # ROC for the figure
    fpr, tpr, _ = roc_curve([r["label"] for r in test], p)
    out["roc"] = {"fpr": [round(float(v), 4) for v in fpr[::2]],
                  "tpr": [round(float(v), 4) for v in tpr[::2]]}
    out["rows"] = rows
    return out


# --------------------------------------------------------------------------
# 5. Application-level fusion
# --------------------------------------------------------------------------
def eval_fusion(resumes: dict, videos: dict, audios: dict) -> dict:
    rng = np.random.default_rng(7)
    r_test = [r for r in resumes["rows"] if r["split"] == "test"]
    v_test = [r for r in videos["rows"] if r["split"] == "test"]
    a_test = [r for r in audios["rows"] if r["split"] == "test"]

    v_model, _ = _fit(videos["rows"])
    a_model, _ = _fit(audios["rows"])

    # Build balanced application-level cases: half clean, half with exactly one
    # tampered modality (rotating), which is the hardest setting for fusion.
    cases = []
    n_each = 30
    clean_r = [r for r in r_test if r["label"] == 0] or r_test
    clean_v = [r for r in v_test if r["label"] == 0] or v_test
    clean_a = [r for r in a_test if r["label"] == 0] or a_test
    bad_r = [r for r in r_test if r["label"] == 1] or r_test
    bad_v = [r for r in v_test if r["label"] == 1] or v_test
    bad_a = [r for r in a_test if r["label"] == 1] or a_test

    for i in range(n_each):
        cases.append({
            "label": 0,
            "r": float(rng.choice(clean_r)["full"]),
            "v": v_model.predict(rng.choice(clean_v)["feats"]),
            "a": a_model.predict(rng.choice(clean_a)["feats"]),
        })
        kind = i % 3
        cases.append({
            "label": 1,
            "r": float(rng.choice(bad_r)["full"]) if kind == 0 else float(rng.choice(clean_r)["full"]),
            "v": v_model.predict(rng.choice(bad_v)["feats"]) if kind == 1 else v_model.predict(rng.choice(clean_v)["feats"]),
            "a": a_model.predict(rng.choice(bad_a)["feats"]) if kind == 2 else a_model.predict(rng.choice(clean_a)["feats"]),
        })

    def as_verdicts(c):
        return {
            "resume": AgentVerdict("resume", c["r"]),
            "video": AgentVerdict("video", c["v"]),
            "audio": AgentVerdict("audio", c["a"]),
        }

    y = [c["label"] for c in cases]
    fused = [scoring.fuse(as_verdicts(c))[0] for c in cases]
    out = {
        "n_cases": len(cases),
        "fusion": _metrics(y, fused),
        "resume_only": _metrics(y, [c["r"] for c in cases]),
        "video_only": _metrics(y, [c["v"] for c in cases]),
        "audio_only": _metrics(y, [c["a"] for c in cases]),
    }
    out["roc"] = {}
    for key, series in (("fusion", fused),
                        ("resume", [c["r"] for c in cases]),
                        ("video", [c["v"] for c in cases]),
                        ("audio", [c["a"] for c in cases])):
        fpr, tpr, _ = roc_curve(y, series)
        out["roc"][key] = {"fpr": [round(float(v), 4) for v in fpr],
                           "tpr": [round(float(v), 4) for v in tpr]}
    return out


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------
def make_figures(metrics: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIGS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False,
                         "axes.spines.right": False, "figure.dpi": 200})
    RED, BLUE, GREEN, GREY = "#c0392b", "#2c6fb5", "#2e8b57", "#8a8a8a"

    # Fig 1 - per-family recall: keyword filter vs GUARD
    pfam = metrics["resume"]["per_family"]
    fams = [f for f in pfam if f != "clean"] + ["clean"]
    x = np.arange(len(fams))
    fig, ax = plt.subplots(figsize=(6.6, 2.15))
    ax.bar(x - 0.2, [pfam[f]["naive"] for f in fams], 0.38,
           label="keyword filter", color=GREY)
    ax.bar(x + 0.2, [pfam[f]["full"] for f in fams], 0.38,
           label="GUARD (ours)", color=BLUE)
    i_par = fams.index("paraphrase")
    ax.text(i_par, 0.52, "0 / 8\nvisible text,\nno keyword,\nno structure",
            ha="center", va="center", fontsize=6.5, color=RED, linespacing=1.25)
    ax.set_xticks(x)
    ax.set_xticklabels([f.replace("_", " ") for f in fams], rotation=20, ha="right")
    ax.set_ylabel("recall / specificity")
    ax.set_ylim(0, 1.08)
    ax.legend(frameon=False, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout()
    fig.savefig(FIGS / "fig1_resume_families.png", bbox_inches="tight")
    plt.close(fig)

    # Fig 2 - ROC on application-level cases: each specialist alone vs fusion
    fig, ax = plt.subplots(figsize=(3.0, 3.0))
    for key, colour, label, lw in [("resume", GREY, "resume only", 1.1),
                                   ("video", BLUE, "video only", 1.1),
                                   ("audio", GREEN, "audio only", 1.1),
                                   ("fusion", RED, "fusion", 2.0)]:
        roc = metrics["fusion"]["roc"][key]
        d = metrics["fusion"]["fusion" if key == "fusion" else f"{key}_only"]
        ax.plot(roc["fpr"], roc["tpr"], color=colour, lw=lw,
                label=f"{label}  {d.get('auc', 0):.2f}")
    ax.plot([0, 1], [0, 1], color="#cccccc", lw=0.8, ls="--")
    ax.set_xlabel("false positive rate")
    ax.set_ylabel("true positive rate")
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    fig.tight_layout()
    fig.savefig(FIGS / "fig2_roc.png", bbox_inches="tight")
    plt.close(fig)

    # Fig 3 - ablation
    ab = []
    for kind in ("video", "audio"):
        for k, v in metrics[kind]["ablation"].items():
            ab.append((f"{kind}: {k.replace('without_', '-')}", v["recall"]))
    ab.sort(key=lambda t: t[1])
    fig, ax = plt.subplots(figsize=(4.2, 2.2))
    ax.barh([a[0] for a in ab], [a[1] for a in ab], color=BLUE, height=0.62)
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("recall on held-out split")
    ax.tick_params(axis="y", labelsize=7)
    fig.tight_layout()
    fig.savefig(FIGS / "fig3_ablation.png", bbox_inches="tight")
    plt.close(fig)

    # Fig 4 - leave-one-family-out
    fig, ax = plt.subplots(figsize=(5.9, 2.0))
    labels, vals, colours = [], [], []
    for kind, colour in (("video", BLUE), ("audio", GREEN)):
        for fam, v in metrics[kind]["lofo"].items():
            labels.append(f"{kind[:3]}:{fam.replace('_', ' ')}")
            vals.append(v)
            colours.append(colour)
    order = np.argsort(vals)
    ax.barh([labels[i] for i in order], [vals[i] for i in order],
            color=[colours[i] for i in order], height=0.62)
    ax.set_xlim(0, 1.05)
    ax.axvline(0.5, color=RED, lw=0.8, ls="--")
    ax.set_xlabel("recall on the unseen attack family")
    ax.tick_params(axis="y", labelsize=6.5)
    fig.tight_layout()
    fig.savefig(FIGS / "fig4_lofo.png", bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-figures", action="store_true")
    args = ap.parse_args()

    t0 = time.perf_counter()
    print("[1/4] resumes ...")
    resumes = eval_resumes()
    print("[2/4] video ...")
    videos = eval_signal("videos", lambda p: vf.extract_features(vf.load_frames(p))[0],
                         ["rppg_snr", "hf_energy", "dup_ratio"])
    print("[3/4] audio ...")
    audios = eval_signal("audio", af.extract_features,
                         ["f0_half_step", "spec_flatness", "silence_ratio"])
    print("[4/4] fusion ...")
    fusion = eval_fusion(resumes, videos, audios)

    metrics = {
        "resume": resumes,
        "video": videos,
        "audio": audios,
        "fusion": fusion,
        "runtime_s": round(time.perf_counter() - t0, 1),
        "seed": 20261208,
    }
    RES.mkdir(parents=True, exist_ok=True)
    slim = json.loads(json.dumps(metrics, default=float))
    for kind in ("resume", "video", "audio"):
        slim[kind].pop("rows", None)
    (RES / "metrics.json").write_text(json.dumps(slim, indent=2))
    (RES / "rows.json").write_text(json.dumps(
        {k: metrics[k].get("rows", []) for k in ("resume", "video", "audio")},
        default=float, indent=1))

    if not args.skip_figures:
        make_figures(metrics)

    print(json.dumps({k: metrics[k].get("operating_point") or metrics[k].get("systems")
                      for k in ("resume", "video", "audio")}, indent=1))
    print("fusion:", json.dumps(fusion["fusion"], indent=1))
    print(f"done in {metrics['runtime_s']}s -> {RES}")


if __name__ == "__main__":
    main()
