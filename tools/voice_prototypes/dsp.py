"""Fasih DDSP synthesizer (method 1): harmonic excitation + noise, each shaped by a per-frame spectral
envelope given in NB mel bands, filtered in the STFT domain. No learned parameters: the same code runs in C."""
import math, torch, numpy as np
SR, HOP, NFFT, NB = 24000, 120, 1024, 80

def mel_basis(nb=NB, nfft=NFFT, sr=SR):
    """triangular interpolation matrix: bands (nb) -> linear bins (nfft//2+1)"""
    m = lambda f: 2595*np.log10(1+f/700.0)
    mi = lambda x: 700*(10**(x/2595.0)-1)
    centers = mi(np.linspace(m(0), m(sr/2), nb))
    bins = np.linspace(0, sr/2, nfft//2+1)
    W = np.zeros((nfft//2+1, nb), np.float32)
    for j in range(nfft//2+1):
        f = bins[j]; k = np.searchsorted(centers, f)
        if k == 0: W[j, 0] = 1
        elif k >= nb: W[j, -1] = 1
        else:
            a = (f-centers[k-1])/(centers[k]-centers[k-1]); W[j, k-1] = 1-a; W[j, k] = a
    return torch.tensor(W)

_W = None
def bands_to_lin(logamp):            # (B,T,NB) natural-log amplitude -> (B,T,F)
    global _W
    if _W is None: _W = mel_basis()
    return logamp @ _W.T

def harmonic_excitation(f0, n):      # f0 (B,T) Hz per frame, 0 = unvoiced -> (B, T*HOP)
    B, T = f0.shape
    f = torch.nn.functional.interpolate(f0[:, None], size=T*HOP, mode="linear", align_corners=False)[:, 0]
    voiced = (f > 1).float()
    phase = 2*math.pi*torch.cumsum(f/SR, 1)
    K = 120
    k = torch.arange(1, K+1, dtype=f.dtype)[None, :, None]
    mask = (k*f[:, None, :] < SR/2*0.95).float()
    s = (torch.cos(k*phase[:, None, :])*mask).sum(1) * torch.sqrt(4*torch.clamp(f, 50)/SR)  # the power of unit white noise
    return s*voiced, voiced

def min_phase(logamp):              # (B,T,F) log amplitude -> complex minimum-phase response (B,T,F)
    c = torch.fft.irfft(logamp, n=NFFT)                  # real cepstrum
    w = torch.zeros(NFFT); w[0] = 1; w[1:NFFT//2] = 2; w[NFFT//2] = 1
    return torch.exp(torch.fft.rfft(c*w, n=NFFT))

def filt(x, env_lin):                # x (B,N) excitation, env_lin (B,T,F) log amp -> (B,N)
    win = torch.hann_window(NFFT)
    X = torch.stft(x, NFFT, HOP, NFFT, win, center=True, return_complex=True)   # (B,F,T')
    T = min(X.shape[-1], env_lin.shape[1])
    G = min_phase(env_lin[:, :T]).transpose(1, 2)
    Y = X[..., :T]*G
    return torch.istft(Y, NFFT, HOP, NFFT, win, center=True, length=x.shape[1])

def synth(f0, harm_env, noise_env, gen=None):
    """f0 (B,T) Hz; harm_env/noise_env (B,T,NB) log amplitude per mel band -> wave (B,T*HOP) in [-1,1]-ish units"""
    B, T = f0.shape
    exc, voiced = harmonic_excitation(f0, T*HOP)
    noise = torch.randn(B, T*HOP, generator=gen)
    h = filt(exc, bands_to_lin(harm_env))
    nz = filt(noise, bands_to_lin(noise_env))
    return h + nz
