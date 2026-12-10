from lsst.daf.butler import Butler

import pyarrow.compute as pc
import pyarrow.parquet as pq
import pyarrow
import numpy as np
import matplotlib.pyplot as plt

butler = Butler("dp2_prep_future", collections=["LSSTCam/runs/DRP/DP2"], instrument="LSSTCam", skymap="lsst_cells_v2")

refs = butler.query_datasets("object_shear_all")

flag_colnames = {'bmask_flags',
 # 'g_pgaussFlux_flags',
 'gauss_flags',
 'gauss_object_flags',
 'gauss_psfReconvolved_flags',
 'gauss_shape_flags',
 'i_gaussFlux_flags',
 'i_pgaussFlux_flags',
 'image_flags',
 'pgauss_flags',
 'pgauss_object_flags',
 'pgauss_shape_flags',
 'psfOriginal_flags',
 'r_gaussFlux_flags',
 'r_pgaussFlux_flags',
 'z_gaussFlux_flags',
 'z_pgaussFlux_flags'}

mdet_filt = [
    ("bmask_flags", "=", 0),
    ("gauss_flags", "=", 0),
    ("gauss_object_flags", "=", 0),
    ('gauss_psfReconvolved_flags', '=', 0),
    ('gauss_shape_flags', '=', 0),
    ('i_gaussFlux_flags', '=', 0),
    ('i_pgaussFlux_flags', '=', 0),
    ('image_flags', '=', 0),
    ('pgauss_flags', '=', 0),
    ('pgauss_object_flags', '=', 0),
    ('pgauss_shape_flags', '=', 0),
    ('psfOriginal_flags', '=', 0),
    ('r_gaussFlux_flags', '=', 0),
    ('r_pgaussFlux_flags', '=', 0),
    ('z_gaussFlux_flags', '=', 0),
    ('z_pgaussFlux_flags', '=', 0),
]

dm_filt = [
    ('is_primary', '=', True),
    ('mfrac', '<', 0.1),
]

typical_filt = [
    ('gauss_snr', '>', 10),
]

meta_filt = [
    ('metaStep', '=', '2m'),
]

filt = mdet_filt + dm_filt + typical_filt + meta_filt

sn2 = 2*(0.22**2)
nbins = 100
bins = np.linspace(-1, 1, nbins+1)
bincenters = 0.5*(bins[1:] + bins[:-1])
binwidth = bincenters[1] - bincenters[0]

n1 = np.zeros(nbins)
n2 = np.zeros(nbins)
w1 = np.zeros(nbins)
w2 = np.zeros(nbins)
w = 0
g1_sum, g2_sum = 0, 0
g1_w_sum, g2_w_sum = 0, 0

for i, ref in enumerate(refs):
    if i >= 2e100:
        break

    cat = pq.read_table(butler.getURI(ref).path, columns=['gauss_g1', 'gauss_g2', 'gauss_g1_g1_Cov', 'gauss_g2_g2_Cov'], filters=filt)
    if len(cat) == 0:
        continue

    _w = (sn2 + cat['gauss_g1_g1_Cov'].to_numpy() + cat['gauss_g2_g2_Cov'].to_numpy())**(-1)
    _n1, _ = np.histogram(cat['gauss_g1'], bins=bins, density=False)
    _n2, _ = np.histogram(cat['gauss_g2'], bins=bins, density=False)
    _w1, _ = np.histogram(cat['gauss_g1'], bins=bins, weights=_w, density=False)
    _w2, _ = np.histogram(cat['gauss_g2'], bins=bins, weights=_w, density=False)
    
    g1_sum += pc.sum(cat['gauss_g1']).as_py()
    g2_sum += pc.sum(cat['gauss_g2']).as_py()

    g1_w_sum += pc.sum(cat['gauss_g1'] * _w).as_py()
    g2_w_sum += pc.sum(cat['gauss_g2'] * _w).as_py()
    
    n1 += _n1
    n2 += _n2

    w1 += _w1
    w2 += _w2

    w += _w.sum()

g1_mean = g1_sum/n1.sum()
g2_mean = g2_sum/n2.sum()

g1_w_mean = g1_w_sum/w
g2_w_mean = g2_w_sum/w

print(f"{g1_mean=}, {g2_mean=}")
print(f"{g1_w_mean=}, {g2_w_mean=}")

plt.bar(bincenters, n1, width=binwidth, alpha=0.7, color='C0', align='center')
plt.bar(bins[:-1], n2, width=binwidth, alpha=0.3, color='C1')

plt.axvline(g1_mean, color='C0', ls='--', label=f'Mean g1 = {g1_mean:.5f}')
plt.axvline(g2_mean, color='C1', ls='--', label=f'Mean g2 = {g2_mean:.5f}')
plt.axvline(0.0, color='k', ls=':')

plt.yscale("log")
plt.legend(loc='best')
plt.xlabel("Mean shear")
plt.ylabel("Normalized distribution")

plt.savefig("dp2_object_shear_mean.pdf")