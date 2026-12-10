#!/usr/bin/env python
"""
Stellar locus colour-colour plot for DP2 release paper.
Outputs: stellar_locus.png
Author: James Mullaney
"""

import numpy as np
import scipy.odr as scipyODR
from scipy.stats import median_abs_deviation
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.patheffects import withStroke
from astropy.coordinates import SkyCoord
from lsst.rsp import RSPDiscovery
from lsst.utils.plotting import publication_plots, stars_cmap

publication_plots.set_rubin_plotstyle()

# --- Stellar locus line fit ---
# Copied from lsst.analysis.tools.actions.keyedData.stellarLocusFit
# (_stellarLocusFit, perpDistance, calcQuartileClippedStats; analysis_tools,
# GPLv3), so that the stellar-locus widths are measured exactly as in the
# analysis_tools wPerp/xPerp/yPerp metrics without importing analysis_tools
# (whose package import pulls in healsparse and other dependencies). Logic is
# unchanged; docstrings are shortened and lsst.pipe.base.Struct is replaced
# by a dict.


def stellar_locus_fit(xs, ys, mags, paramDict):
    """Fit a straight line to a segment of the stellar locus.

    An ODR line fit to the points in the box given by xMin/xMax/yMin/yMax
    (starting from the guess mFixed/bFixed), then two refits using the
    points between the perpendiculars through the ends of the line, clipped
    at nSigmaToClip1 and then nSigmaToClip2 (quartile-based sigma) in
    perpendicular distance. Returns a dict with the final gradient ``mODR``
    and intercept ``bODR`` (NaN if fewer than minObjectForFit points
    remain), and ``fitPoints``, a boolean array of the points used in the
    final fit.
    """
    fitParams = {}
    goodPoints = np.isfinite(xs) & np.isfinite(ys) & np.isfinite(mags)

    fitPoints = (
        goodPoints
        & (xs > paramDict["xMin"])
        & (xs < paramDict["xMax"])
        & (ys > paramDict["yMin"])
        & (ys < paramDict["yMax"])
    )
    if sum(fitPoints) < paramDict["minObjectForFit"]:
        return _fit_params_nans(fitPoints)

    linear = scipyODR.polynomial(1)

    fitData = scipyODR.Data(xs[fitPoints], ys[fitPoints])
    odr = scipyODR.ODR(
        fitData, linear, beta0=[paramDict["bFixed"], paramDict["mFixed"]]
    )
    params = odr.run()
    mODR0 = float(params.beta[1])
    bODR0 = float(params.beta[0])
    mPerp0 = -1.0 / mODR0

    # Loop twice over the fit and include sigma clipping of points
    # perpendicular to the fit line (stricter on first iteration).
    for nSigmaToClip in [paramDict["nSigmaToClip1"], paramDict["nSigmaToClip2"]]:
        # Having found the initial fit calculate perpendicular ends.
        # When the gradient is really steep we need to use the
        # y limits of the fit line rather than the x ones.
        if np.abs(mODR0) > 1:
            yPerpMin = paramDict["yMin"]
            xPerpMin = (yPerpMin - bODR0) / mODR0
            yPerpMax = paramDict["yMax"]
            xPerpMax = (yPerpMax - bODR0) / mODR0
        else:
            yPerpMin = mODR0 * paramDict["xMin"] + bODR0
            xPerpMin = paramDict["xMin"]
            yPerpMax = mODR0 * paramDict["xMax"] + bODR0
            xPerpMax = paramDict["xMax"]

        bPerpMin = yPerpMin - mPerp0 * xPerpMin
        bPerpMax = yPerpMax - mPerp0 * xPerpMax

        # Use these perpendicular lines to choose the data and refit.
        fitPoints = (ys > mPerp0 * xs + bPerpMin) & (ys < mPerp0 * xs + bPerpMax)
        if sum(fitPoints) < paramDict["minObjectForFit"]:
            return _fit_params_nans(fitPoints)

        # Compute two points along the line (making sure not to extrapolate
        # way off the plot limits, especially for the near vertical fits).
        if np.abs(mODR0) > 1:
            p1 = np.array([1.0, mODR0 + bODR0])
            p2 = np.array([(1.0 - bODR0) / mODR0, 1.0])
        else:
            p1 = np.array([0, bODR0])
            p2 = np.array([-bODR0 / mODR0, 0])
        if np.abs(sum(p1 - p2)) < 1e-12:  # p1 and p2 must be different.
            if np.abs(mODR0) > 1:
                p2 = np.array([(1.5 - bODR0) / mODR0, 1.5])
            else:
                p2 = np.array([(1.0 - bODR0) / mODR0, 1.0])

        # Sigma clip points based on perpendicular distance (in mmag) to
        # current fit.
        fitDists = (
            np.array(perp_distance(p1, p2, zip(xs[fitPoints], ys[fitPoints]))) * 1000
        )
        clipValue = quartile_clip_value(fitDists, nSigmaToClip=nSigmaToClip)
        allDists = np.array(perp_distance(p1, p2, zip(xs, ys))) * 1000
        keep = np.abs(allDists) <= clipValue
        fitPoints &= keep
        if sum(fitPoints) < paramDict["minObjectForFit"]:
            return _fit_params_nans(fitPoints)
        fitData = scipyODR.Data(xs[fitPoints], ys[fitPoints])
        odr = scipyODR.ODR(fitData, linear, beta0=[bODR0, mODR0])
        params = odr.run()
        mODR0 = params.beta[1]
        bODR0 = params.beta[0]

    fitParams["mODR"] = float(params.beta[1])
    fitParams["bODR"] = float(params.beta[0])
    fitParams["fitPoints"] = fitPoints
    return fitParams


def _fit_params_nans(fitPoints):
    return {"mODR": np.nan, "bODR": np.nan, "fitPoints": fitPoints}


def perp_distance(p1, p2, points):
    """Signed perpendicular distances of points from the line through p1, p2."""
    if sum(p2 - p1) == 0:
        raise ValueError(f"Must supply two different points for p1, p2. Got {p1}, {p2}")
    points = list(points)
    if len(points) == 0:
        raise ValueError("Must provied a non-empty zip() list of points.")

    # Recommendation from numpy docs for 2d cross product.
    def cross2d(x, y):
        return x[..., 0] * y[..., 1] - x[..., 1] * y[..., 0]

    return cross2d(p2 - p1, points - p1) / np.linalg.norm(p2 - p1)


def quartile_clip_value(dataArray, nSigmaToClip=3.0):
    """Clipping threshold of calcQuartileClippedStats: nSigmaToClip times
    the interquartile-range estimate of the standard deviation."""
    quartiles = np.percentile(dataArray, [25, 50, 75])
    interQuartileDistance = quartiles[2] - quartiles[0]
    return nSigmaToClip * 0.74 * interQuartileDistance


# --- Query ---
discovery = RSPDiscovery("dp2")
service = discovery.get_tap_client()
assert service is not None

query = """
SELECT TOP 1000000
objectId, coord_ra, coord_dec,
u_psfMag,u_psfMagErr,u_extendedness,u_psfFlux_flag,u_extendedness_flag,u_psfFlux,u_psfFluxErr,u_pixelFlags_saturatedCenter,
g_psfMag,g_psfMagErr,g_extendedness,g_psfFlux_flag,g_extendedness_flag,
r_psfMag,r_psfMagErr,r_extendedness,r_psfFlux_flag,r_extendedness_flag,
i_psfMag,i_psfMagErr,i_extendedness,i_psfFlux_flag,i_extendedness_flag,
z_psfMag,z_psfMagErr,z_extendedness,z_psfFlux_flag,z_extendedness_flag,
y_psfMag,y_psfMagErr,y_extendedness,y_psfFlux_flag,y_extendedness_flag,
detect_isIsolated
FROM dp2.Object
WHERE (
        g_psfMag <22.5
    AND g_psfFlux_flag =0
    AND g_extendedness =0
    AND g_extendedness_flag =0
    AND g_pixelFlags_saturatedCenter =0
    AND r_psfMag <22.5
    AND r_psfFlux_flag =0
    AND r_extendedness =0
    AND r_extendedness_flag =0
    AND r_pixelFlags_saturatedCenter =0
    AND i_psfFlux_flag =0
    AND i_extendedness =0
    AND i_extendedness_flag =0
    AND i_pixelFlags_saturatedCenter =0
    AND i_psfFlux / i_psfFluxErr >200
    AND z_psfMag <22.5
    AND z_psfFlux_flag =0
    AND z_pixelFlags_saturatedCenter =0
    AND y_psfMag <22.5
    AND y_psfFlux_flag =0
    AND y_pixelFlags_saturatedCenter =0
    AND detect_isIsolated =1
           )
"""

print("Performing TAP query job")
job = service.submit_job(query)
job.run()
job.wait(phases=["COMPLETED", "ERROR"])
print("Job phase is", job.phase)
if job.phase == "ERROR":
    job.raise_if_error()
assert job.phase == "COMPLETED"
results = job.fetch_result().to_table()

# --- Galactic coordinates ---
coords = SkyCoord(
    ra=results["coord_ra"], dec=results["coord_dec"], unit="deg", frame="icrs"
)
results["l"] = coords.galactic.l.deg
results["b"] = coords.galactic.b.deg

# --- Subsample ---
idx = np.random.choice(len(results), size=300000, replace=False)
subset = results[idx]

gr = subset["g_psfMag"] - subset["r_psfMag"]
ri = subset["r_psfMag"] - subset["i_psfMag"]
iz = subset["i_psfMag"] - subset["z_psfMag"]
ug = subset["u_psfMag"] - subset["g_psfMag"]
usnr = subset["u_psfFlux"] / subset["u_psfFluxErr"]
b = subset["b"]

umask = (
    (usnr > 50)
    & (subset["u_psfFlux_flag"] == 0)
    & (subset["u_pixelFlags_saturatedCenter"] == 0)
)

panels = [
    (gr, ri, "g - r (mag)", "r - i (mag)", (-0.8, 2.8), (-0.5, 2.5), 120, 20, None),
    (ri, iz, "r - i (mag)", "i - z (mag)", (-0.4, 3.2), (-0.2, 1.2), 180, 20, None),
    (ug, gr, "u - g (mag)", "g - r (mag)", (-0.2, 2.8), (-0.2, 1.5), 180, 20, umask),
]

# --- Locus widths ---
# Perpendicular width of straight segments of each locus, measured on the
# same objects as plotted below. The fit (ODR line fit with iterative
# perpendicular sigma clipping) is the one used by the analysis_tools
# stellar-locus metrics (wPerp, xPerp, yPerp), with the same fitting boxes
# and initial guesses (atools/stellarLocus.py). The ugr segment has no
# analysis_tools equivalent; its box was chosen by eye from the figure.
# Unlike the analysis_tools metrics, no extinction correction is applied
# (the |b| > 20 deg cut is used instead, as for the figure).
print("Measuring locus widths")

clipping = {"nSigmaToClip1": 3.5, "nSigmaToClip2": 5.0, "minObjectForFit": 7}
segments = [
    # (name, plot label, label side, panel index, fit box and initial guess)
    # Segments with a plot label are marked on the figure (a box around the
    # points used and a line across the locus along which their distances are
    # measured); the others are only measured. The label side (+1/-1) puts the
    # label at the left/right end of the line across the locus, looking along
    # the segment towards larger x (or larger y for steep segments).
    (
        "w (gri, blue)",
        "$w$",
        -1,
        0,
        {
            "xMin": 0.28,
            "xMax": 1.0,
            "yMin": 0.02,
            "yMax": 0.48,
            "mFixed": 0.483,
            "bFixed": -0.042,
        },
    ),
    (
        "x (gri, red)",
        "$x$",
        +1,
        0,
        {
            "xMin": 1.05,
            "xMax": 1.55,
            "yMin": 0.78,
            "yMax": 1.62,
            "mFixed": 60.0,
            "bFixed": -75.0,
        },
    ),
    (
        "y (riz)",
        "$y$",
        -1,
        1,
        {
            "xMin": 0.82,
            "xMax": 2.01,
            "yMin": 0.37,
            "yMax": 0.90,
            "mFixed": 0.385,
            "bFixed": 0.064,
        },
    ),
    (
        "ugr",
        None,
        -1,
        2,
        {
            "xMin": 0.85,
            "xMax": 1.6,
            "yMin": 0.25,
            "yMax": 0.65,
            "mFixed": 0.5,
            "bFixed": -0.15,
        },
    ),
]

rmag = np.ma.filled(subset["r_psfMag"], np.nan).astype(float)

# Fitted segments to draw on each panel:
# (x ends, y ends, half width of the fitted region, label, side).
fitted_segments = {i: [] for i in range(len(panels))}

for name, label, side, ipanel, box in segments:
    x, y, extra_mask = panels[ipanel][0], panels[ipanel][1], panels[ipanel][8]
    mask = np.isfinite(x) & np.isfinite(y) & (np.abs(b) > 20)
    if extra_mask is not None:
        mask &= extra_mask
    xs = np.ma.filled(x[mask], np.nan).astype(float)
    ys = np.ma.filled(y[mask], np.nan).astype(float)
    mags = rmag[mask]

    fit = stellar_locus_fit(xs, ys, mags, {**box, **clipping})
    if not np.isfinite(fit["mODR"]):
        print(f"{name}: fit failed")
        continue
    fp = fit["fitPoints"]
    m, c = fit["mODR"], fit["bODR"]
    # Signed perpendicular distance from the fitted line, in mmag.
    dist = (ys[fp] - (m * xs[fp] + c)) / np.sqrt(1 + m**2) * 1000
    print(
        f"{name}: sigma_MAD = {median_abs_deviation(dist, scale='normal'):.1f} mmag, "
        f"median = {np.median(dist):.1f} mmag, N = {fp.sum()}, "
        f"slope = {m:.3f}, intercept = {c:.3f}"
    )

    # Ends of the fitted range, as in stellar_locus_fit: the box's y limits
    # for steep lines, its x limits otherwise. Together with the largest
    # perpendicular distance of the points kept by the sigma clipping, these
    # define the region of colour-colour space whose points are used.
    if np.abs(m) > 1:
        y_ends = np.array([box["yMin"], box["yMax"]])
        x_ends = (y_ends - c) / m
    else:
        x_ends = np.array([box["xMin"], box["xMax"]])
        y_ends = m * x_ends + c
    half_width = np.max(np.abs(dist)) / 1000  # mag
    fitted_segments[ipanel].append((x_ends, y_ends, half_width, label, side))

# --- Plot ---
print("Generating the plot")

# The white outline (as for the labels) makes the dashes stand out against
# the dense parts of the loci.
segment_style = {
    "color": "red",
    "lw": 1.2,
    "ls": "--",
    "zorder": 3,
    "path_effects": [withStroke(linewidth=3, foreground="white")],
}

fig, axes = plt.subplots(1, 3, figsize=(15, 5), layout="constrained")

for ax, (x, y, xlabel, ylabel, xlim, ylim, bins, threshold, extra_mask) in zip(
    axes, panels
):
    mask = np.isfinite(x) & np.isfinite(y) & (np.abs(b) > 20)
    if extra_mask is not None:
        mask &= extra_mask
    xm, ym = x[mask], y[mask]
    print(f"{xlabel},{ylabel}: {np.sum(mask)} objects")

    H, xedges, yedges = np.histogram2d(xm, ym, bins=bins, range=[xlim, ylim])
    H_masked = np.where(H < threshold, np.nan, H)

    im = ax.imshow(
        H_masked.T,
        origin="lower",
        aspect="auto",
        extent=[xedges[0], xedges[-1], yedges[0], yedges[-1]],
        cmap=stars_cmap(),
        norm=LogNorm(),
        interpolation="nearest",
    )

    ix = np.searchsorted(xedges, xm, side="right").clip(1, len(xedges) - 1) - 1
    iy = np.searchsorted(yedges, ym, side="right").clip(1, len(yedges) - 1) - 1
    sparse = H[ix, iy] < threshold

    ax.scatter(xm[sparse], ym[sparse], s=1, color="k", alpha=0.5, zorder=2)

    ax.set_xlabel(xlabel, fontsize=16)
    ax.set_ylabel(ylabel, fontsize=16)
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    ax.minorticks_on()
    ax.tick_params(axis="both", labelsize=14)

# Remove the colorbar, as one can't use a consistent colorbar across all three plots.
# cbar = fig.colorbar(im, ax=axes, label='Points Per Bin', pad=0.01)
# cbar.ax.set_ylabel('')
# cbar.ax.text(0.6, 0.5, 'Points Per Bin', transform=cbar.ax.transAxes,
#              ha='center', va='center', rotation=90, fontsize=14, color='k',
#              path_effects=[withStroke(linewidth=3, foreground='white')])
# cbar.ax.tick_params(labelsize=14)
# cbar.set_ticks([20, 100])
# cbar.set_ticklabels(['20', r'$10^2$'])
# cbar.ax.minorticks_off()

# --- Fitted segments ---
# For each marked segment: a box around the points used for the width (the
# fitted range along the locus, and out to the largest perpendicular distance
# kept by the clipping), and a line across the locus through the centre of
# the box, the direction along which the perpendicular distances are measured.
# Both are perpendicular in colour-colour space, where the distances are
# measured, so they look skewed on the page where the two axes have different
# scales (e.g. the riz panel). The layout is finalised first so that the label
# offsets, which are set on the page, point along the lines as drawn.
fig.draw_without_rendering()
label_offset = 8  # points beyond the end of the line across the locus

for ipanel, ax in enumerate(axes):
    for x_ends, y_ends, half_width, label, side in fitted_segments[ipanel]:
        if label is None:
            continue
        ends = np.column_stack([x_ends, y_ends])
        along = (ends[1] - ends[0]) / np.linalg.norm(ends[1] - ends[0])
        perp = np.array([-along[1], along[0]])  # 90 deg anticlockwise
        offset = half_width * perp

        corners = np.array(
            [
                ends[0] - offset,
                ends[1] - offset,
                ends[1] + offset,
                ends[0] + offset,
                ends[0] - offset,
            ]
        )
        ax.plot(corners[:, 0], corners[:, 1], **segment_style)

        centre = ends.mean(axis=0)
        line = np.array([centre - offset, centre + offset])
        ax.plot(line[:, 0], line[:, 1], **segment_style)

        # Label just beyond one end of the line, offset along its on-page
        # direction.
        on_page = np.diff(ax.transData.transform(line), axis=0)[0]
        on_page /= np.linalg.norm(on_page)
        ax.annotate(
            label,
            xy=centre + side * offset,
            xytext=side * label_offset * on_page,
            textcoords="offset points",
            ha="center",
            va="center",
            fontsize=14,
            color=segment_style["color"],
            path_effects=[withStroke(linewidth=3, foreground="white")],
            zorder=4,
        )

# --- Save ---
fig.savefig("stellar_locus.png", dpi=150, bbox_inches="tight")
print("Saved stellar_locus.png")
