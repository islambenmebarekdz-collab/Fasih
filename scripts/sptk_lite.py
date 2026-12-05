"""The one function Fasih's training uses from pysptk, in numpy, for systems where pysptk has no ready-made
build (Windows). sp2mc: power spectrum -> mel-cepstrum, as SPTK computes it (real cepstrum, then the frequency
transform freqt). Same results as pysptk.sp2mc to float precision. Author: Riad Assoum (Fasih), GPL-3.0."""
import numpy as np


def freqt(c, order, alpha):
    """SPTK's freqt on each row of c (frames x cepstrum): the cepstrum warped to the mel scale given by alpha."""
    c = np.atleast_2d(np.asarray(c, dtype=np.float64))
    n, m1 = c.shape
    b = 1.0 - alpha * alpha
    g = np.zeros((n, order + 1))
    for i in range(m1 - 1, -1, -1):
        d = g.copy()
        g[:, 0] = c[:, i] + alpha * d[:, 0]
        if order >= 1:
            g[:, 1] = b * d[:, 0] + alpha * d[:, 1]
        for j in range(2, order + 1):
            g[:, j] = d[:, j - 1] + alpha * (d[:, j] - g[:, j - 1])
    return g


def sp2mc(powerspec, order, alpha):
    p = np.asarray(powerspec, dtype=np.float64)
    one = p.ndim == 1
    c = np.fft.irfft(np.log(np.atleast_2d(p)))
    c[:, 0] /= 2.0
    out = freqt(c[:, :c.shape[1] // 2 + 1], order, alpha)
    return out[0] if one else out
