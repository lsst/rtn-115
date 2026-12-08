"""
DP2 ShearObject: distribution of gauss_g1 / gauss_g2 in the no-shear catalog.

Selection: no-shear metadetect step, primary objects and all metadetect
flags clear. Both the plain mean and the inverse-variance weighted mean are
computed, with per-object weight
``1 / (2 * SIGMA_E**2 + Cov(g1, g1) + Cov(g2, g2))``.

Usage
-----
    python bin/dp2_object_shear_mean.py [--recompute]

The aggregated histogram counts and means are cached in ``CACHEFILE``.
If that file exists it is used directly (no Butler needed), so the plot
can be iterated on without re-reading the catalog. Pass ``--recompute``
to re-run the aggregation and overwrite the cache.
"""

import argparse
import os
import sys

import numpy as np

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from tqdm import tqdm

from lsst.utils.plotting import publication_plots

publication_plots.set_rubin_plotstyle()

REPO = "dp2_prep"
COLLECTIONS = ["LSSTCam/runs/DRP/DP2"]
DATASET = "object_shear_all"
OUTFILE = "./figures/dp2_object_shear_mean.pdf"
CACHEFILE = "./data/dp2_object_shear_mean.csv"

# Shape noise per component, used in the inverse-variance weights.
SIGMA_E = 0.22

# Objects are kept only if all of these are zero. g_pgaussFlux_flags is
# deliberately left out.
FLAG_COLUMNS = [
    "bmask_flags",
    "gauss_flags",
    "gauss_object_flags",
    "gauss_psfReconvolved_flags",
    "gauss_shape_flags",
    "i_gaussFlux_flags",
    "i_pgaussFlux_flags",
    "image_flags",
    "pgauss_flags",
    "pgauss_object_flags",
    "pgauss_shape_flags",
    "psfOriginal_flags",
    "r_gaussFlux_flags",
    "r_pgaussFlux_flags",
    "z_gaussFlux_flags",
    "z_pgaussFlux_flags",
]
SHEAR_COLUMNS = ["gauss_g1", "gauss_g2"]
COV_COLUMNS = ["gauss_g1_g1_Cov", "gauss_g2_g2_Cov"]
COLUMNS = SHEAR_COLUMNS + COV_COLUMNS + ["is_primary", "metaStep"] + FLAG_COLUMNS
EDGES = np.linspace(-1.0, 1.0, 101)


def accumulate(butler):
    """Per-tract histograms and running sums, to avoid holding 2.5e9 rows."""
    counts = {c: np.zeros(len(EDGES) - 1, dtype=np.int64) for c in SHEAR_COLUMNS}
    total = {c: 0.0 for c in SHEAR_COLUMNS}
    w_total = {c: 0.0 for c in SHEAR_COLUMNS}
    w_sum = 0.0
    n = 0
    # Values outside the histogram range are included in the means but not
    # in the histogram, so count them.
    n_outside = {c: 0 for c in SHEAR_COLUMNS}

    refs = butler.query_datasets(DATASET, limit=None)
    for ref in tqdm(refs, desc=DATASET, unit="tract"):
        table = butler.get(ref, parameters={"columns": COLUMNS})
        if len(table) == 0:
            continue
        select = np.asarray(table["metaStep"]) == "ns"
        select &= np.asarray(table["is_primary"])
        for col in FLAG_COLUMNS:
            select &= np.asarray(table[col]) == 0

        g = {c: np.asarray(table[c], dtype=np.float64)[select] for c in SHEAR_COLUMNS}
        cov = sum(np.asarray(table[c], dtype=np.float64)[select] for c in COV_COLUMNS)
        w = 1.0 / (2.0 * SIGMA_E**2 + cov)
        # Drop objects with a non-finite shear or weight, so both components
        # and both means use the same objects.
        finite = np.isfinite(w)
        for c in SHEAR_COLUMNS:
            finite &= np.isfinite(g[c])
        w = w[finite]

        for c in SHEAR_COLUMNS:
            gc = g[c][finite]
            counts[c] += np.histogram(gc, bins=EDGES)[0]
            total[c] += gc.sum()
            w_total[c] += (gc * w).sum()
            n_outside[c] += int(np.sum((gc < EDGES[0]) | (gc > EDGES[-1])))
        w_sum += w.sum()
        n += int(finite.sum())

    means = {c: total[c] / n for c in SHEAR_COLUMNS}
    wmeans = {c: w_total[c] / w_sum for c in SHEAR_COLUMNS}
    return counts, means, wmeans, n, n_outside


def save_cache(counts, means, wmeans, n, n_outside):
    """Write the aggregated counts, means and sample sizes to CACHEFILE.

    The means, weighted means, sample sizes and numbers of values outside
    the histogram range go in ``# key,value`` comment lines; the table below
    them has one row per histogram bin.
    """
    with open(CACHEFILE, "w") as f:
        for c in counts:
            f.write(f"# {c}_mean,{float(means[c])!r}\n")
            f.write(f"# {c}_wmean,{float(wmeans[c])!r}\n")
            f.write(f"# {c}_n,{n}\n")
            f.write(f"# {c}_n_outside,{n_outside[c]}\n")
        f.write("bin_lo,bin_hi," + ",".join(counts) + "\n")
        for i in range(len(EDGES) - 1):
            row = [repr(float(EDGES[i])), repr(float(EDGES[i + 1]))]
            row += [str(int(counts[c][i])) for c in counts]
            f.write(",".join(row) + "\n")


def load_cache():
    """Read the bin edges, counts and means back from CACHEFILE."""
    meta = {}
    rows = []
    with open(CACHEFILE) as f:
        for line in f:
            line = line.strip()
            if line.startswith("#"):
                key, value = line.lstrip("# ").split(",")
                meta[key] = value
            elif line:
                rows.append(line.split(","))
    names = rows[0]
    data = np.array(rows[1:], dtype=np.float64)
    edges = np.append(data[:, 0], data[-1, 1])
    counts = {c: data[:, names.index(c)].astype(np.int64) for c in names[2:]}
    if any(f"{c}_wmean" not in meta for c in counts):
        sys.exit(
            f"{CACHEFILE} predates the current selection and weighted means; "
            "rerun with --recompute."
        )
    means = {c: float(meta[f"{c}_mean"]) for c in counts}
    wmeans = {c: float(meta[f"{c}_wmean"]) for c in counts}
    for c in counts:
        print(
            f"{c}: n = {meta.get(f'{c}_n')}, "
            f"outside [{edges[0]}, {edges[-1]}] = {meta.get(f'{c}_n_outside')}"
        )
    return edges, counts, means, wmeans


def plot(edges, counts, means):
    fig, ax = plt.subplots()
    for c, color, label in (("gauss_g1", "C0", "g_1"), ("gauss_g2", "C1", "g_2")):
        ax.stairs(counts[c], edges, color=color, linewidth=1.5, label=f"${label}$")
        ax.axvline(
            means[c],
            color=color,
            linestyle="--",
            linewidth=2,
            label=f"Mean ${label}$ = {means[c]:.5f}",
        )
    ax.axvline(0.0, color="black", linestyle=":", linewidth=2)
    ax.set_yscale("log")
    ax.set_xlabel("Shear component ($g_1$, $g_2$)")
    ax.set_ylabel("Number of objects per bin")
    ax.legend(loc="upper right")
    fig.savefig(OUTFILE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--recompute",
        action="store_true",
        help="Re-run the aggregation from the Butler and overwrite the cache",
    )
    args = parser.parse_args()

    if args.recompute or not os.path.exists(CACHEFILE):
        from lsst.daf.butler import Butler

        butler = Butler(REPO, collections=COLLECTIONS)
        counts, means, wmeans, n, n_outside = accumulate(butler)
        save_cache(counts, means, wmeans, n, n_outside)

    edges, counts, means, wmeans = load_cache()
    print("mean:", means)
    print("weighted mean:", wmeans)
    plot(edges, counts, means)
