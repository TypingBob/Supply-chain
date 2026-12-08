"""Figure helpers for facility-rate sweep results."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def _save(fig: plt.Figure, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=170, bbox_inches="tight")
    plt.close(fig)


def rate_lines(
    rows: list[dict],
    metrics: list[tuple[str, str]],
    title: str,
    path: Path,
) -> None:
    """One or more metrics vs facility failure rate f."""
    rates = [r["f_rate"] for r in rows]
    fig, axes = plt.subplots(1, len(metrics), figsize=(5.2 * len(metrics), 4.5), squeeze=False)
    for ax, (key, ylabel) in zip(axes[0], metrics):
        ys = [row.get(key) if row.get(key) is not None else 0.0 for row in rows]
        ax.plot(rates, ys, marker="o", color="#2f6f8f")
        ax.set_xlabel("facility failure rate f")
        ax.set_ylabel(ylabel)
        ax.set_title(ylabel)
        if key == "p_buildable":
            ax.set_ylim(0, 1.05)
    fig.suptitle(title, y=1.02)
    _save(fig, path)


def histogram(samples: list[float], title: str, xlabel: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.5))
    if not samples:
        ax.text(0.5, 0.5, "No data", ha="center", va="center")
        ax.axis("off")
    else:
        ax.hist(
            samples,
            bins=min(30, max(8, int(np.sqrt(len(samples))))),
            color="#2f6f8f",
            edgecolor="white",
        )
        ax.axvline(np.mean(samples), color="#a33b3b", ls="--", label=f"mean={np.mean(samples):.1f}")
        ax.axvline(np.median(samples), color="#3a7d44", ls=":", label=f"median={np.median(samples):.1f}")
        ax.set_xlabel(xlabel)
        ax.set_ylabel("count")
        ax.set_title(title)
        ax.legend(frameon=False)
    _save(fig, path)


def barh_counts(
    pairs: list[tuple[str, int]],
    title: str,
    path: Path,
    label_fn: Callable[[str], str] | None = None,
    top_n: int = 15,
) -> None:
    items = pairs[:top_n]
    fig, ax = plt.subplots(figsize=(9, 0.38 * max(len(items), 1) + 1.6))
    if not items:
        ax.text(0.5, 0.5, "No data", ha="center", va="center")
        ax.axis("off")
    else:
        labels = [(label_fn(k) if label_fn else k) for k, _ in items][::-1]
        vals = [v for _, v in items][::-1]
        ax.barh(labels, vals, color="#2f6f8f")
        ax.set_xlabel("trial count")
        ax.set_title(title)
    _save(fig, path)


def outcome_bars(n_buildable: int, uncovered_total: int, title: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(["buildable", "uncovered"], [n_buildable, uncovered_total], color=["#3a7d44", "#a33b3b"])
    ax.set_ylabel("trials")
    ax.set_title(title)
    _save(fig, path)
