/* rawi_native: Rawi diacritizer inference without onnxruntime. Plain C99, no dependencies.
 * Speaks the rawi_host protocol of Fasih (see _Rawi in arabic/ar_tashkeel.py). usage: rawi_native <ignored> <weights.rawn> [conf]
 * (the first argument keeps the slot of the onnxruntime path so it can replace rawi_host.exe unchanged).
 * Model: char embedding -> 2-layer bidirectional LSTM -> presence head (sigmoid) + value head (softmax).
 * class = presence>0 ? argmax(value) : 0 ; conf = presence>0 ? min(sigmoid(p), max softmax) : 1-sigmoid(p). */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#ifdef _WIN32
#include <windows.h>
#include <io.h>
#include <fcntl.h>
typedef wchar_t pchar;
#define FOPEN(p) _wfopen(p, L"rb")
#else
typedef char pchar;
#define FOPEN(p) fopen(p, "rb")
#endif

#define H 256
#define G (4 * H)
static uint32_t V, E, D;
static float *emb, *wih[2][2], *whh[2][2], *bb[2][2], *pw, *pb, *vw, *vb;

static float dot(const float *a, const float *b, int n) {
    float s0 = 0, s1 = 0, s2 = 0, s3 = 0, s4 = 0, s5 = 0, s6 = 0, s7 = 0;
    for (int i = 0; i < n; i += 8) {
        s0 += a[i] * b[i];     s1 += a[i + 1] * b[i + 1]; s2 += a[i + 2] * b[i + 2]; s3 += a[i + 3] * b[i + 3];
        s4 += a[i + 4] * b[i + 4]; s5 += a[i + 5] * b[i + 5]; s6 += a[i + 6] * b[i + 6]; s7 += a[i + 7] * b[i + 7];
    }
    return ((s0 + s4) + (s1 + s5)) + ((s2 + s6) + (s3 + s7));
}
/* out[r] = W[r,:] . x for r < rows (row-major, n a multiple of 8). The AVX2/FMA kernel is picked at run time
 * (x86 only); the portable kernel is used everywhere else. Either one is deterministic on a given machine. */
static void rows_portable(const float *W, int rows, int n, const float *x, float *out) {
    for (int r = 0; r < rows; r++) out[r] = dot(x, W + (size_t)r * n, n);
}
#if (defined(__x86_64__) || defined(__i386__)) && defined(__GNUC__)
#include <immintrin.h>
__attribute__((target("avx2,fma")))
static void rows_avx2(const float *W, int rows, int n, const float *x, float *out) {
    int r = 0;
    for (; r + 4 <= rows; r += 4) {
        const float *w0 = W + (size_t)r * n, *w1 = w0 + n, *w2 = w1 + n, *w3 = w2 + n;
        __m256 a0 = _mm256_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, b0 = a0, b1 = a0, b2 = a0, b3 = a0;
        for (int i = 0; i < n; i += 16) {
            __m256 xa = _mm256_loadu_ps(x + i), xb = _mm256_loadu_ps(x + i + 8);
            a0 = _mm256_fmadd_ps(_mm256_loadu_ps(w0 + i), xa, a0); b0 = _mm256_fmadd_ps(_mm256_loadu_ps(w0 + i + 8), xb, b0);
            a1 = _mm256_fmadd_ps(_mm256_loadu_ps(w1 + i), xa, a1); b1 = _mm256_fmadd_ps(_mm256_loadu_ps(w1 + i + 8), xb, b1);
            a2 = _mm256_fmadd_ps(_mm256_loadu_ps(w2 + i), xa, a2); b2 = _mm256_fmadd_ps(_mm256_loadu_ps(w2 + i + 8), xb, b2);
            a3 = _mm256_fmadd_ps(_mm256_loadu_ps(w3 + i), xa, a3); b3 = _mm256_fmadd_ps(_mm256_loadu_ps(w3 + i + 8), xb, b3);
        }
        __m256 v[4] = {_mm256_add_ps(a0, b0), _mm256_add_ps(a1, b1), _mm256_add_ps(a2, b2), _mm256_add_ps(a3, b3)};
        for (int k = 0; k < 4; k++) {
            __m128 l = _mm_add_ps(_mm256_castps256_ps128(v[k]), _mm256_extractf128_ps(v[k], 1));
            l = _mm_add_ps(l, _mm_movehl_ps(l, l)); l = _mm_add_ss(l, _mm_shuffle_ps(l, l, 1));
            out[r + k] = _mm_cvtss_f32(l);
        }
    }
    for (; r < rows; r++) out[r] = dot(x, W + (size_t)r * n, n);
}
/* out[t*G + r] = W[r,:] . X[t,:] for all rows and t < n; 4 rows x 2 time steps per tile so each weight load is used twice */
__attribute__((target("avx2,fma")))
static void proj_avx2(const float *W, int rows, int in, const float *X, int n, float *out) {
    int t = 0;
    for (; t + 2 <= n; t += 2) {
        const float *x0 = X + (size_t)t * in, *x1 = x0 + in;
        for (int r = 0; r < rows; r += 4) {
            const float *w0 = W + (size_t)r * in, *w1 = w0 + in, *w2 = w1 + in, *w3 = w2 + in;
            __m256 a0 = _mm256_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, b0 = a0, b1 = a0, b2 = a0, b3 = a0;
            for (int i = 0; i < in; i += 8) {
                __m256 xa = _mm256_loadu_ps(x0 + i), xb = _mm256_loadu_ps(x1 + i), w;
                w = _mm256_loadu_ps(w0 + i); a0 = _mm256_fmadd_ps(w, xa, a0); b0 = _mm256_fmadd_ps(w, xb, b0);
                w = _mm256_loadu_ps(w1 + i); a1 = _mm256_fmadd_ps(w, xa, a1); b1 = _mm256_fmadd_ps(w, xb, b1);
                w = _mm256_loadu_ps(w2 + i); a2 = _mm256_fmadd_ps(w, xa, a2); b2 = _mm256_fmadd_ps(w, xb, b2);
                w = _mm256_loadu_ps(w3 + i); a3 = _mm256_fmadd_ps(w, xa, a3); b3 = _mm256_fmadd_ps(w, xb, b3);
            }
            __m256 v[8] = {a0, a1, a2, a3, b0, b1, b2, b3};
            for (int k = 0; k < 8; k++) {
                __m128 l = _mm_add_ps(_mm256_castps256_ps128(v[k]), _mm256_extractf128_ps(v[k], 1));
                l = _mm_add_ps(l, _mm_movehl_ps(l, l)); l = _mm_add_ss(l, _mm_shuffle_ps(l, l, 1));
                out[(size_t)(t + k / 4) * G + r + (k & 3)] = _mm_cvtss_f32(l);
            }
        }
    }
    for (; t < n; t++) rows_avx2(W, rows, in, X + (size_t)t * in, out + (size_t)t * G);
}
__attribute__((target("avx2,fma")))
static __m256 exp8(__m256 x) {
    x = _mm256_max_ps(_mm256_min_ps(x, _mm256_set1_ps(88.0f)), _mm256_set1_ps(-87.0f));
    __m256 fx = _mm256_round_ps(_mm256_mul_ps(x, _mm256_set1_ps(1.44269504089f)), _MM_FROUND_TO_NEAREST_INT | _MM_FROUND_NO_EXC);
    __m256 r = _mm256_fnmadd_ps(fx, _mm256_set1_ps(0.693359375f), x);
    r = _mm256_fnmadd_ps(fx, _mm256_set1_ps(-2.12194440e-4f), r);
    __m256 p = _mm256_set1_ps(1.9875691500E-4f);
    p = _mm256_fmadd_ps(p, r, _mm256_set1_ps(1.3981999507E-3f)); p = _mm256_fmadd_ps(p, r, _mm256_set1_ps(8.3334519073E-3f));
    p = _mm256_fmadd_ps(p, r, _mm256_set1_ps(4.1665795894E-2f)); p = _mm256_fmadd_ps(p, r, _mm256_set1_ps(1.6666665459E-1f));
    p = _mm256_fmadd_ps(p, r, _mm256_set1_ps(5.0000001201E-1f));
    p = _mm256_fmadd_ps(_mm256_mul_ps(p, r), r, _mm256_add_ps(r, _mm256_set1_ps(1.0f)));
    __m256i e = _mm256_slli_epi32(_mm256_add_epi32(_mm256_cvtps_epi32(fx), _mm256_set1_epi32(127)), 23);
    return _mm256_mul_ps(p, _mm256_castsi256_ps(e));
}
__attribute__((target("avx2,fma")))
static __m256 sig8(__m256 x) {
    __m256 one = _mm256_set1_ps(1.0f);
    return _mm256_div_ps(one, _mm256_add_ps(one, exp8(_mm256_sub_ps(_mm256_setzero_ps(), x))));
}
__attribute__((target("avx2,fma")))
static __m256 tanh8(__m256 x) { return _mm256_fmsub_ps(_mm256_set1_ps(2.0f), sig8(_mm256_add_ps(x, x)), _mm256_set1_ps(1.0f)); }
__attribute__((target("avx2,fma")))
static void cell_avx2(const float *z, float *c, float *h) {
    for (int k = 0; k < 256; k += 8) {
        __m256 i = sig8(_mm256_loadu_ps(z + k)), f = sig8(_mm256_loadu_ps(z + 256 + k));
        __m256 g = tanh8(_mm256_loadu_ps(z + 512 + k)), o = sig8(_mm256_loadu_ps(z + 768 + k));
        __m256 cc = _mm256_fmadd_ps(f, _mm256_loadu_ps(c + k), _mm256_mul_ps(i, g));
        _mm256_storeu_ps(c + k, cc); _mm256_storeu_ps(h + k, _mm256_mul_ps(o, tanh8(cc)));
    }
}

__attribute__((target("avx512f")))
static void rows_avx512(const float *W, int rows, int n, const float *x, float *out) {
    int r = 0;
    for (; r + 4 <= rows; r += 4) {
        const float *w0 = W + (size_t)r * n, *w1 = w0 + n, *w2 = w1 + n, *w3 = w2 + n;
        __m512 a0 = _mm512_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, b0 = a0, b1 = a0, b2 = a0, b3 = a0;
        for (int i = 0; i < n; i += 32) {
            __m512 xa = _mm512_loadu_ps(x + i), xb = _mm512_loadu_ps(x + i + 16);
            a0 = _mm512_fmadd_ps(_mm512_loadu_ps(w0 + i), xa, a0); b0 = _mm512_fmadd_ps(_mm512_loadu_ps(w0 + i + 16), xb, b0);
            a1 = _mm512_fmadd_ps(_mm512_loadu_ps(w1 + i), xa, a1); b1 = _mm512_fmadd_ps(_mm512_loadu_ps(w1 + i + 16), xb, b1);
            a2 = _mm512_fmadd_ps(_mm512_loadu_ps(w2 + i), xa, a2); b2 = _mm512_fmadd_ps(_mm512_loadu_ps(w2 + i + 16), xb, b2);
            a3 = _mm512_fmadd_ps(_mm512_loadu_ps(w3 + i), xa, a3); b3 = _mm512_fmadd_ps(_mm512_loadu_ps(w3 + i + 16), xb, b3);
        }
        out[r] = _mm512_reduce_add_ps(_mm512_add_ps(a0, b0)); out[r + 1] = _mm512_reduce_add_ps(_mm512_add_ps(a1, b1));
        out[r + 2] = _mm512_reduce_add_ps(_mm512_add_ps(a2, b2)); out[r + 3] = _mm512_reduce_add_ps(_mm512_add_ps(a3, b3));
    }
    for (; r < rows; r++) out[r] = dot(x, W + (size_t)r * n, n);
}
__attribute__((target("avx512f")))
static void proj_avx512(const float *W, int rows, int in, const float *X, int n, float *out) {
    int t = 0;
    for (; t + 2 <= n; t += 2) {
        const float *x0 = X + (size_t)t * in, *x1 = x0 + in;
        for (int r = 0; r < rows; r += 4) {
            const float *w0 = W + (size_t)r * in, *w1 = w0 + in, *w2 = w1 + in, *w3 = w2 + in;
            __m512 a0 = _mm512_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, b0 = a0, b1 = a0, b2 = a0, b3 = a0;
            for (int i = 0; i < in; i += 16) {
                __m512 xa = _mm512_loadu_ps(x0 + i), xb = _mm512_loadu_ps(x1 + i), w;
                w = _mm512_loadu_ps(w0 + i); a0 = _mm512_fmadd_ps(w, xa, a0); b0 = _mm512_fmadd_ps(w, xb, b0);
                w = _mm512_loadu_ps(w1 + i); a1 = _mm512_fmadd_ps(w, xa, a1); b1 = _mm512_fmadd_ps(w, xb, b1);
                w = _mm512_loadu_ps(w2 + i); a2 = _mm512_fmadd_ps(w, xa, a2); b2 = _mm512_fmadd_ps(w, xb, b2);
                w = _mm512_loadu_ps(w3 + i); a3 = _mm512_fmadd_ps(w, xa, a3); b3 = _mm512_fmadd_ps(w, xb, b3);
            }
            float *o0 = out + (size_t)t * G + r, *o1 = o0 + G;
            o0[0] = _mm512_reduce_add_ps(a0); o0[1] = _mm512_reduce_add_ps(a1); o0[2] = _mm512_reduce_add_ps(a2); o0[3] = _mm512_reduce_add_ps(a3);
            o1[0] = _mm512_reduce_add_ps(b0); o1[1] = _mm512_reduce_add_ps(b1); o1[2] = _mm512_reduce_add_ps(b2); o1[3] = _mm512_reduce_add_ps(b3);
        }
    }
    for (; t < n; t++) rows_avx512(W, rows, in, X + (size_t)t * in, out + (size_t)t * G);
}

/* recurrent weights stored as fp16 (half the memory traffic, the recurrence is cache-bandwidth bound); math stays fp32 */
__attribute__((target("avx512f")))
static void rows_h512(const uint16_t *W, int rows, int n, const float *x, float *out) {
    for (int r = 0; r + 4 <= rows; r += 4) {
        const uint16_t *w0 = W + (size_t)r * n, *w1 = w0 + n, *w2 = w1 + n, *w3 = w2 + n;
        __m512 a0 = _mm512_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, b0 = a0, b1 = a0, b2 = a0, b3 = a0;
        for (int i = 0; i < n; i += 32) {
            __m512 xa = _mm512_loadu_ps(x + i), xb = _mm512_loadu_ps(x + i + 16);
#define LH(p, o) _mm512_cvtph_ps(_mm256_loadu_si256((const __m256i *)((p) + i + (o))))
            a0 = _mm512_fmadd_ps(LH(w0, 0), xa, a0); b0 = _mm512_fmadd_ps(LH(w0, 16), xb, b0);
            a1 = _mm512_fmadd_ps(LH(w1, 0), xa, a1); b1 = _mm512_fmadd_ps(LH(w1, 16), xb, b1);
            a2 = _mm512_fmadd_ps(LH(w2, 0), xa, a2); b2 = _mm512_fmadd_ps(LH(w2, 16), xb, b2);
            a3 = _mm512_fmadd_ps(LH(w3, 0), xa, a3); b3 = _mm512_fmadd_ps(LH(w3, 16), xb, b3);
        }
        out[r] = _mm512_reduce_add_ps(_mm512_add_ps(a0, b0)); out[r + 1] = _mm512_reduce_add_ps(_mm512_add_ps(a1, b1));
        out[r + 2] = _mm512_reduce_add_ps(_mm512_add_ps(a2, b2)); out[r + 3] = _mm512_reduce_add_ps(_mm512_add_ps(a3, b3));
    }
}
__attribute__((target("avx2,fma,f16c")))
static void to_half(const float *src, uint16_t *dst, size_t n) {
    for (size_t i = 0; i < n; i += 8) _mm_storeu_si128((__m128i *)(dst + i), _mm256_cvtps_ph(_mm256_loadu_ps(src + i), _MM_FROUND_TO_NEAREST_INT | _MM_FROUND_NO_EXC));
}
static uint16_t *uhh[2][2];
static int use_h = 0;

/* recurrent matrix repacked so one block of 8 rows x one chunk of the input is contiguous: a single linear stream */
static float *upk[2][2]; static int upk_w = 0;      /* upk_w: chunk width (16 AVX-512, 8 AVX2), 0 = not packed */
static void pack_u(const float *U, float *dst, int cw) {
    for (int rb = 0; rb < G / 8; rb++) for (int kc = 0; kc < H / cw; kc++) for (int j = 0; j < 8; j++)
        memcpy(dst + (((size_t)rb * (H / cw) + kc) * 8 + j) * cw, U + (size_t)(rb * 8 + j) * H + kc * cw, cw * sizeof(float));
}
__attribute__((target("avx512f")))
static void rec_p512(const float *P, const float *x, float *out) {
    _mm_prefetch((const char *)P, _MM_HINT_T0);
    for (int rb = 0; rb < G / 8; rb++) {
        __m512 a0 = _mm512_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, a4 = a0, a5 = a0, a6 = a0, a7 = a0;
        const float *p = P + (size_t)rb * H * 8;
        for (int kc = 0; kc < H / 16; kc++, p += 128) {
            _mm_prefetch((const char *)(p + 128 * 12), _MM_HINT_T0); _mm_prefetch((const char *)(p + 128 * 12 + 16), _MM_HINT_T0); _mm_prefetch((const char *)(p + 128 * 12 + 32), _MM_HINT_T0); _mm_prefetch((const char *)(p + 128 * 12 + 48), _MM_HINT_T0);
            _mm_prefetch((const char *)(p + 128 * 12 + 64), _MM_HINT_T0); _mm_prefetch((const char *)(p + 128 * 12 + 80), _MM_HINT_T0); _mm_prefetch((const char *)(p + 128 * 12 + 96), _MM_HINT_T0); _mm_prefetch((const char *)(p + 128 * 12 + 112), _MM_HINT_T0);
            __m512 xv = _mm512_loadu_ps(x + kc * 16);
            a0 = _mm512_fmadd_ps(_mm512_loadu_ps(p), xv, a0);       a1 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 16), xv, a1);
            a2 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 32), xv, a2);  a3 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 48), xv, a3);
            a4 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 64), xv, a4);  a5 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 80), xv, a5);
            a6 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 96), xv, a6);  a7 = _mm512_fmadd_ps(_mm512_loadu_ps(p + 112), xv, a7);
        }
        float *o = out + rb * 8;
        o[0] = _mm512_reduce_add_ps(a0); o[1] = _mm512_reduce_add_ps(a1); o[2] = _mm512_reduce_add_ps(a2); o[3] = _mm512_reduce_add_ps(a3);
        o[4] = _mm512_reduce_add_ps(a4); o[5] = _mm512_reduce_add_ps(a5); o[6] = _mm512_reduce_add_ps(a6); o[7] = _mm512_reduce_add_ps(a7);
    }
}
__attribute__((target("avx2,fma")))
static void rec_p256(const float *P, const float *x, float *out) {
    for (int rb = 0; rb < G / 8; rb++) {
        __m256 a0 = _mm256_setzero_ps(), a1 = a0, a2 = a0, a3 = a0, a4 = a0, a5 = a0, a6 = a0, a7 = a0;
        const float *p = P + (size_t)rb * H * 8;
        for (int kc = 0; kc < H / 8; kc++, p += 64) {
            __m256 xv = _mm256_loadu_ps(x + kc * 8);
            a0 = _mm256_fmadd_ps(_mm256_loadu_ps(p), xv, a0);       a1 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 8), xv, a1);
            a2 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 16), xv, a2);  a3 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 24), xv, a3);
            a4 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 32), xv, a4);  a5 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 40), xv, a5);
            a6 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 48), xv, a6);  a7 = _mm256_fmadd_ps(_mm256_loadu_ps(p + 56), xv, a7);
        }
        __m256 v[8] = {a0, a1, a2, a3, a4, a5, a6, a7};
        for (int k = 0; k < 8; k++) {
            __m128 l = _mm_add_ps(_mm256_castps256_ps128(v[k]), _mm256_extractf128_ps(v[k], 1));
            l = _mm_add_ps(l, _mm_movehl_ps(l, l)); l = _mm_add_ss(l, _mm_shuffle_ps(l, l, 1));
            out[rb * 8 + k] = _mm_cvtss_f32(l);
        }
    }
}
#define HAVE_AVX2_KERNEL 1
#endif
static int use_avx2 = 0;
static void proj_portable(const float *W, int rows, int in, const float *X, int n, float *out) {
    for (int t = 0; t < n; t++) rows_portable(W, rows, in, X + (size_t)t * in, out + (size_t)t * G);
}
static void (*proj_k)(const float *, int, int, const float *, int, float *) = proj_portable;
/* rows in blocks of 16 so a block of weights (32 KB at in=512) stays in L1 while all time steps stream past it */
static void proj_fn(const float *W, int rows, int in, const float *X, int n, float *out) {
    for (int r0 = 0; r0 < rows; r0 += 16) proj_k(W + (size_t)r0 * in, 16, in, X, n, out + r0);
}
static void (*rows_fn)(const float *, int, int, const float *, float *) = rows_portable;
static void pick_kernel(void) {
#ifdef HAVE_AVX2_KERNEL
    __builtin_cpu_init();
    if (__builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma")) { rows_fn = rows_avx2; proj_k = proj_avx2; use_avx2 = 1; upk_w = getenv("RAWI_NO_PACK") ? 0 : 8;
        if (__builtin_cpu_supports("avx512f") && !getenv("RAWI_NO_AVX512")) { rows_fn = rows_avx512; proj_k = proj_avx512; if (upk_w) upk_w = 16; if (getenv("RAWI_FP16")) use_h = 1; } }
#endif
}
static float sigm(float x) { return 1.0f / (1.0f + expf(-x)); }

static int wver = 1;                                  /* 1: fp32 weights, 2: fp16 weights (converted to fp32 at load) */
static float h2f(uint16_t h) {
    uint32_t s = (uint32_t)(h >> 15) << 31, e = (h >> 10) & 31, m = h & 1023, u;
    if (e == 0) {
        if (!m) u = s;
        else { int k = 0; while (!(m & 1024)) { m <<= 1; k++; } m &= 1023; u = s | ((uint32_t)(113 - k) << 23) | (m << 13); }
    } else if (e == 31) u = s | 0x7F800000u | (m << 13);
    else u = s | ((e + 112) << 23) | (m << 13);
    float f; memcpy(&f, &u, 4); return f;
}
static float *rd_f(FILE *f, size_t n) {
    float *p = malloc(n * sizeof *p);
    if (!p) return NULL;
    if (wver == 1) { if (fread(p, sizeof *p, n, f) != n) return NULL; return p; }
    uint16_t *b = malloc(n * 2);
    if (!b || fread(b, 2, n, f) != n) return NULL;
    for (size_t i = 0; i < n; i++) p[i] = h2f(b[i]);
    free(b); return p;
}
static int load(const pchar *path) {
    FILE *f = FOPEN(path); if (!f) return 0;
    char m[4]; uint32_t h[6];
    if (fread(m, 1, 4, f) != 4 || memcmp(m, "RAWN", 4) || fread(h, 4, 6, f) != 6 || (h[0] != 1 && h[0] != 2) || h[3] != H || h[4] != 2) return 0;
    wver = (int)h[0]; V = h[1]; E = h[2]; D = h[5];
    if (E % 8 || E > 512) return 0;
    emb = rd_f(f, (size_t)V * E); if (!emb) return 0;
    for (int l = 0; l < 2; l++) for (int d = 0; d < 2; d++) {
        size_t in = l == 0 ? E : 2 * H;
        wih[l][d] = rd_f(f, (size_t)G * in); whh[l][d] = rd_f(f, (size_t)G * H); bb[l][d] = rd_f(f, G);
        if (!wih[l][d] || !whh[l][d] || !bb[l][d]) return 0;
    }
#ifdef HAVE_AVX2_KERNEL
    if (use_h) for (int l = 0; l < 2; l++) for (int d = 0; d < 2; d++) { uhh[l][d] = malloc((size_t)G * H * 2); to_half(whh[l][d], uhh[l][d], (size_t)G * H); }
#endif
#ifdef HAVE_AVX2_KERNEL
    if (upk_w) for (int l = 0; l < 2; l++) for (int d = 0; d < 2; d++) { upk[l][d] = malloc((size_t)G * H * sizeof(float)); pack_u(whh[l][d], upk[l][d], upk_w); }
#endif
    pw = rd_f(f, 2 * H); pb = rd_f(f, 1); vw = rd_f(f, (size_t)D * 2 * H); vb = rd_f(f, D);
    fclose(f);
    return pw && pb && vw && vb;
}

/* one layer, both directions. x: n x in (row-major); y: n x 2H */
static float *tbl[2]; static unsigned char *tblok[2];
static void dirpass(int l, int d, const float *x, int in, int n, float *y, float *proj, const int64_t *ids) {
    {
        const float *W = wih[l][d], *U = whh[l][d], *B = bb[l][d];
        if (l == 0) {                  /* layer 0 sees only the embedding: W.emb[c] + b is cached per character */
            if (!tbl[d]) { tbl[d] = malloc((size_t)V * G * sizeof(float)); tblok[d] = calloc(V, 1); }
            for (int t = 0; t < n; t++) {
                int64_t c = ids[t]; float *e = tbl[d] + (size_t)c * G;
                if (!tblok[d][c]) { rows_fn(W, G, in, x + (size_t)t * in, e); for (int g = 0; g < G; g++) e[g] += B[g]; tblok[d][c] = 1; }
                memcpy(proj + (size_t)t * G, e, G * sizeof(float));
            }
        } else {
            proj_fn(W, G, in, x, n, proj);
            for (int t = 0; t < n; t++) { float *pt = proj + (size_t)t * G; for (int g = 0; g < G; g++) pt[g] += B[g]; }
        }
        float h[H] = {0}, c[H] = {0}, z[G];
        for (int s = 0; s < n; s++) {
            int t = d ? n - 1 - s : s; const float *pt = proj + (size_t)t * G;
#ifdef HAVE_AVX2_KERNEL
            if (use_h) rows_h512(uhh[l][d], G, H, h, z);
            else if (upk_w == 16) rec_p512(upk[l][d], h, z);
            else if (upk_w == 8) rec_p256(upk[l][d], h, z);
            else
#endif
            rows_fn(U, G, H, h, z);
            for (int g = 0; g < G; g++) z[g] += pt[g];
#ifdef HAVE_AVX2_KERNEL
            if (use_avx2) cell_avx2(z, c, h); else
#endif
            for (int k = 0; k < H; k++) {
                float i = sigm(z[k]), fg = sigm(z[H + k]), gg = tanhf(z[2 * H + k]), o = sigm(z[3 * H + k]);
                c[k] = fg * c[k] + i * gg; h[k] = o * tanhf(c[k]);
            }
            memcpy(y + (size_t)t * 2 * H + d * H, h, sizeof h);
        }
    }
}

/* the two directions of a layer are independent: with 2+ cores each runs on its own thread (results are identical) */
typedef struct { int l, d, in, n; const float *x; float *y, *proj; const int64_t *ids; } job_t;
#ifdef _WIN32
static DWORD WINAPI jobmain(LPVOID p) { job_t *j = p; dirpass(j->l, j->d, j->x, j->in, j->n, j->y, j->proj, j->ids); return 0; }
#else
#include <pthread.h>
#include <unistd.h>
static void *jobmain(void *p) { job_t *j = p; dirpass(j->l, j->d, j->x, j->in, j->n, j->y, j->proj, j->ids); return NULL; }
#endif
static int ncpu(void) {
#ifdef _WIN32
    SYSTEM_INFO si; GetSystemInfo(&si); return (int)si.dwNumberOfProcessors;
#else
    return (int)sysconf(_SC_NPROCESSORS_ONLN);
#endif
}
static int threads_ok = -1;
static float *projd[2];
static void layer(int l, const float *x, int in, int n, float *y, const int64_t *ids) {
    if (threads_ok < 0) threads_ok = ncpu() >= 2 && !getenv("RAWI_ONE_THREAD");
    if (!threads_ok || n < 16) {
        for (int d = 0; d < 2; d++) dirpass(l, d, x, in, n, y, projd[0], ids);
        return;
    }
    job_t j = {l, 1, in, n, x, y, projd[1], ids};
#ifdef _WIN32
    HANDLE th = CreateThread(NULL, 0, jobmain, &j, 0, NULL);
    if (!th) { for (int d = 0; d < 2; d++) dirpass(l, d, x, in, n, y, projd[0], ids); return; }
    dirpass(l, 0, x, in, n, y, projd[0], ids);
    WaitForSingleObject(th, INFINITE); CloseHandle(th);
#else
    pthread_t th;
    if (pthread_create(&th, NULL, jobmain, &j)) { for (int d = 0; d < 2; d++) dirpass(l, d, x, in, n, y, projd[0], ids); return; }
    dirpass(l, 0, x, in, n, y, projd[0], ids);
    pthread_join(th, NULL);
#endif
}

static int rd(void *b, size_t n) { return fread(b, 1, n, stdin) == n; }
static void wr(const void *b, size_t n) { fwrite(b, 1, n, stdout); }

static int run(const pchar *wpath, int want_conf) {
    pick_kernel();
    if (!load(wpath)) { fprintf(stderr, "rawi_native: cannot load weights\n"); return 3; }
    int64_t *ids = NULL; int32_t *res = NULL; float *cf = NULL, *x0 = NULL, *y0 = NULL, *y1 = NULL; size_t cap = 0;
    float *lg = malloc(D * sizeof *lg);
    for (;;) {
        uint32_t n;
        if (!rd(&n, 4)) break;
        if (n > 100000) return 4;
        if (n > cap) {
            cap = n * 2;
            ids = realloc(ids, cap * sizeof *ids); res = realloc(res, cap * sizeof *res); cf = realloc(cf, cap * sizeof *cf);
            x0 = realloc(x0, cap * E * sizeof *x0); y0 = realloc(y0, cap * 2 * H * sizeof *y0);
            y1 = realloc(y1, cap * 2 * H * sizeof *y1); projd[0] = realloc(projd[0], cap * G * sizeof(float)); projd[1] = realloc(projd[1], cap * G * sizeof(float));
            if (!ids || !res || !cf || !x0 || !y0 || !y1 || !projd[0] || !projd[1]) return 5;
        }
        if (n && !rd(ids, n * sizeof *ids)) break;
        if (n == 0) { wr(&n, 4); fflush(stdout); continue; }
        int bad = 0;
        for (uint32_t i = 0; i < n; i++) {
            if (ids[i] < 0 || ids[i] >= (int64_t)V) { bad = 1; break; }
            memcpy(x0 + (size_t)i * E, emb + (size_t)ids[i] * E, E * sizeof *x0);
        }
        if (bad) { uint32_t e = 0xFFFFFFFFu; wr(&e, 4); fflush(stdout); continue; }
        layer(0, x0, (int)E, (int)n, y0, ids);
        layer(1, y0, 2 * H, (int)n, y1, ids);
        for (uint32_t i = 0; i < n; i++) {
            const float *hh = y1 + (size_t)i * 2 * H;
            float p0, mx = -1e30f; int arg = 0;
            rows_fn(pw, 1, 2 * H, hh, &p0); float p = pb[0] + p0;
            rows_fn(vw, (int)D, 2 * H, hh, lg);
            for (uint32_t j = 0; j < D; j++) { lg[j] += vb[j]; if (lg[j] > mx) { mx = lg[j]; arg = (int)j; } }
            float pr = sigm(p);
            if (p > 0) {
                float sum = 0; for (uint32_t j = 0; j < D; j++) sum += expf(lg[j] - mx);
                float sm = 1.0f / sum; res[i] = arg; cf[i] = pr < sm ? pr : sm;
            } else { res[i] = 0; cf[i] = 1.0f - pr; }
        }
        wr(&n, 4); wr(res, n * sizeof *res); if (want_conf) wr(cf, n * sizeof *cf); fflush(stdout);
    }
    return 0;
}

#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
    _setmode(_fileno(stdin), _O_BINARY); _setmode(_fileno(stdout), _O_BINARY);
    if (argc < 3) return 1;
    return run(argv[2], argc > 3 && argv[3][0] == L'c');
}
#else
int main(int argc, char **argv) {
    if (argc < 3) return 1;
    return run(argv[2], argc > 3 && argv[3][0] == 'c');
}
#endif
