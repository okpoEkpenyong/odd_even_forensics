#!/usr/bin/env python3
"""Annotated Wilson interval explainer figures.
Run: python analysis/wilson_explainer.py
Output: analysis/figures/wilson_anatomy.(png|pdf), wilson_sample_size.(png|pdf)
"""
from math import sqrt
from pathlib import Path
import matplotlib.pyplot as plt

OUT = Path("analysis/figures"); OUT.mkdir(parents=True, exist_ok=True)
BLUE, LIGHT, GREY, RED = "#1f77b4", "#d6e6f5", "#555555", "#c0392b"

def wilson(k, n, z=1.959963984540054):
    p = k / n
    d = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / d
    m = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return max(0, c - m), min(1, c + m)

def pct(x, d=1):
    return f"{100 * x:.{d}f}%"

def save(fig, stem):
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"{stem}.{ext}", dpi=300, bbox_inches="tight")
    plt.close(fig)

def anatomy(k=8, n=40, control=(0, 40),
            title="How to read the Wilson 95% confidence interval used in the experiment"):
    p = k / n
    lo, hi = wilson(k, n)
    fig, ax = plt.subplots(figsize=(14, 7))
    ax.set_xlim(0, 0.5); ax.set_ylim(-1.6, 1.95)

    # the interval itself
    ax.fill_between([lo, hi], -0.42, 0.42, color=LIGHT, zorder=0)
    ax.hlines(0, lo, hi, color=BLUE, lw=6, zorder=3)
    ax.vlines([lo, hi], -0.2, 0.2, color=BLUE, lw=6, zorder=3)
    ax.plot(p, 0, "o", ms=24, color=BLUE, mec="white", mew=2.5, zorder=4)
    ax.text((lo + hi) / 2, -0.32, "true rate anywhere within this range",
            ha="center", fontsize=11, style="italic", color=GREY)

    # labels with arrows
    kw = dict(ha="center", fontsize=15,
              arrowprops=dict(arrowstyle="->", lw=2, color="black"))
    ax.annotate(f"OBSERVED RATE\n{k} odd / {n} trials = {pct(p, 0)}",
                xy=(p, 0.12), xytext=(p, 1.15), fontweight="bold", **kw)
    ax.annotate(f"LOWER BOUND\n{pct(lo)}", xy=(lo, 0.2),
                xytext=(lo - 0.07, 0.85), **kw)
    ax.annotate(f"UPPER BOUND\n{pct(hi)}", xy=(hi, 0.2),
                xytext=(hi + 0.04, 0.85), **kw)

    # width bracket
    ax.annotate("", xy=(lo, -0.72), xytext=(hi, -0.72),
                arrowprops=dict(arrowstyle="<->", lw=2, color=GREY))
    ax.text((lo + hi) / 2, -0.62, f"width: {100 * (hi - lo):.1f} percentage points",
            ha="center", va="bottom", fontsize=13, color=GREY)

    # asymmetry arrows
    for end, x0 in ((lo, p), (hi, p)):
        ax.annotate("", xy=(end, -1.08), xytext=(x0, -1.08),
                    arrowprops=dict(arrowstyle="->", lw=2.5, color=RED))
    ax.text((lo + p) / 2, -1.3, f"{100 * (p - lo):.1f} pts below the dot",
            ha="center", fontsize=12, color=RED)
    ax.text((hi + p) / 2, -1.3, f"{100 * (hi - p):.1f} pts above the dot",
            ha="center", fontsize=12, color=RED)
    ax.text(p, -1.52, "Not symmetric: the interval leans towards 50%",
            ha="center", fontsize=12, color=RED, fontweight="bold")

    # optional: reference line from a control condition
    if control:
        kc, nc = control
        _, hic = wilson(kc, nc)
        ax.axvline(hic, ls="--", lw=1.8, color=GREY, zorder=1)
        verdict = ("lower bound is above this: unlikely to be the same rate"
                   if lo > hic else "the intervals overlap: cannot tell them apart")
        #ax.text(hic + 0.004, 1.68,
        #        f"Upper end of a {kc}/{nc} control: {pct(hic)}\n({verdict})",
        #         fontsize=11, color=GREY, va="center")

    ax.set_xticks([i / 10 for i in range(0, 6)])
    ax.set_xticklabels([f"{i * 10}%" for i in range(0, 6)], fontsize=14)
    ax.set_xticks([i / 20 for i in range(0, 11)], minor=True)
    ax.grid(axis="x", which="major", alpha=0.3)
    ax.set_xlabel("Odd response rate (odd answers / all trials)", fontsize=15)
    ax.set_yticks([])
    for s in ("left", "right", "top"):
        ax.spines[s].set_visible(False)
    ax.set_title(title, loc="center", fontsize=20, pad=14)

    note = (
        "The Dot represents what we observed and the Line is the range of true rates matching the data "
        "(Wilson 95% interval). A wider line means fewer trials.\n"
        "95% confidence: if the experiment were repeated many times, about 95% of intervals built "
        "this way would contain the true rate.\n"
        "Assumes a fixed number of independent trials, two outcomes (odd / not odd) and the same "
        "probability on every trial."
    )
    #fig.text(0.07, 0.02, note, fontsize=13, va="bottom")
    fig.subplots_adjust(bottom=0.24)
    save(fig, "wilson_anatomy")

def sample_size():
    rows = [("0 / 20", 0, 20), ("2 / 10", 2, 10), ("8 / 40", 8, 40), ("32 / 160", 32, 160)]
    fig, ax = plt.subplots(figsize=(12, 5.2))
    for i, (_, k, n) in enumerate(rows):
        p = k / n
        lo, hi = wilson(k, n)
        ax.errorbar(p, i, xerr=[[p - lo], [hi - p]], fmt="o", ms=13, capsize=9,
                    lw=3.5, color=BLUE)
        ax.text(hi + 0.012, i, f"{pct(lo)} to {pct(hi)}", va="center", fontsize=13)
    ax.text(0.30, 0, "0 hits is not exactly zero", va="center", fontsize=12, color=RED)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{r[0]} trials" for r in rows], fontsize=14)
    ax.invert_yaxis()
    ax.set_xlim(-0.02, 0.6)
    ax.set_xticks([i / 10 for i in range(0, 7)])
    ax.set_xticklabels([f"{i * 10}%" for i in range(0, 7)], fontsize=13)
    ax.grid(axis="x", alpha=0.3)
    ax.set_xlabel("Odd response rate", fontsize=14)
    ax.set_title("Line length depends on the number of trials\n"
                 "(rows 2-4 all observe 20%)", loc="center", pad=14, fontsize=16)
    fig.text(0.08, -0.02, "Row labels = odd answers / trials. Lines are Wilson 95% intervals.",
             fontsize=10)
    save(fig, "wilson_sample_size")

if __name__ == "__main__":
    anatomy()
    sample_size()
    print(f"Saved to {OUT.resolve()}")