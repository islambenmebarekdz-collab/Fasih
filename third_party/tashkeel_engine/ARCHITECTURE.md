# BARQ Architecture & Model Format

This document describes the internal execution pipeline, the `TZSH`/`TASH` binary model format, and the `LightningBiIrab` neural model used by BARQ.

---

## 1. Execution Pipeline

The C++ entry points are `Diacritizer::diacritize` and `Diacritizer::diacritize_lines` (`cpp/include/tashkeel/diacritizer.hpp`). The C API exposes `barq_diacritize`, `barq_diacritize_into`, and `barq_diacritize_batch` (along with `tashkeel_*` aliases in `cpp/include/tashkeel/tashkeel.h`). Inference is stateless with respect to the loaded model and uses thread-local scratch buffers so concurrent calls run lock-free.

```text
UTF-8 Input Text
   |
   v
[1. Lexer & Symbol Mapper]  (arabic_utf8.hpp)
   |  - Strips/normalizes transient marks; tracks punctuation boundaries
   |    (BK_HARD, BK_COMMA, BK_OPEN, BK_CLOSE, BK_OTHER) and digit context
   |  - Maps Arabic base letters (0..36, plus 37 for non-standard) -> uint8_t[]
   v
[2. Surface & Particle Analyzer]  (arabic_grammar.hpp + particles_table.inc)
   |  - 1,024-slot open-addressing FNV-1a table -> 28 particle classes (NUM_PARTICLES = 28)
   |  - Proclitic segmentation and verb-prefix heuristics
   v
[3. Dual-FST & Morphological Lattice Builder]  (bit_fst.hpp + diacritizer.cpp)
   |  - Lookup across Primary FST (348,291 words) + Overlay FST (+6,796 words)
   |  - Relaxed Alef/Hamza/Teh-Marbuta fallback with 2-way 8,192-set cache
   |  - Morphological analyzer: proclitics + 12 attached suffixes (SUFFIXES[12])
   |  - Split-BFS compact GBDTs: OOV (1,275 trees) + Morph (384 trees)
   |  - Syntactic case-ending expansion (MAX_CANDS = 24 -> pruned to beam_k_lim = 10)
   v
[4. Neural I'rab Inference (LightningBiIrab)]  (neural_irab.hpp)
   |  - Token input: word_emb[32] + 4x hash_emb[32] + proj(dense[48]+part[16]+pos[16])[32]
   |  - 3 x (Dilated Depthwise Conv1D + Bi-GLRU + FFN) in O(L) time, chunks <= 256 tokens
   |  - Scores end[15], fam[5], tan[2], pron[4] log-probabilities & CRF transitions
   v
[5. Syntactic Viterbi & Pass-2 Core Decoder]  (diacritizer.cpp)
   |  - Evaluates structural transitions (24-role matrix, CoreBg hash table,
   |    Valency table, ExtraCore, Arabic grammar constraints)
   |  - Tracks structural SynState hypotheses (depth, idafa, pp, head/prev NP family)
   |  - Pass-2 Core2 GBDT refinement (410 trees, 80 features, branch-and-bound
   |    pruning + within-group stem ranking + AVX2/NEON SIMD traversal) & UTF-8 emission
   v
Diacritized UTF-8 Output
```

---

## 2. Binary Model Format (`models/barq.tash`)

### 2.1 Outer `TZSH` Compressed Container

To reduce package and APK size without requiring an external `zlib` dependency, `models/barq.tash` wraps the runtime image in a 16-byte `TZSH` container (`CompressedFileHeader` in `cpp/include/tashkeel/format.hpp`):

| Field | Type | Value in `barq.tash` | Notes |
|---|---|---|---|
| `magic` | `uint32_t` | `0x48535A54` (`"TZSH"` in little-endian) | Lossless compressed container identifier |
| `method` | `uint16_t` | `2` (`TASH_COMP_DEFLATE_PF`) | Structural `TPF2` pre-filter + raw RFC-1951 DEFLATE (Zopfli-15); also supports `1` (`TASH_COMP_DEFLATE`) |
| `flags` | `uint16_t` | `0` | Reserved |
| `uncompressed_size` | `uint32_t` | `14,490,904` bytes | Exact inner `.tash` image size |
| `crc32` | `uint32_t` | `0x1F0F799B` | Verified via slice-by-8 IEEE CRC-32 |

At load time, `tiny_inflate_raw` (`cpp/include/tashkeel/tiny_inflate.hpp`) inflates the bitstream in a single pass using an 11-bit canonical Huffman lookup table (`INFLATE_LUT_BITS = 11`), `unfilter_tash_image` (`cpp/include/tashkeel/tash_prefilter.hpp`) reconstructs the exact image when `method == 2`, and BARQ verifies `crc32_ieee(...) == ch->crc32` before binding data pointers. Uncompressed raw `.tash` images can also be loaded directly via read-only memory mapping (`mmap` on POSIX, `CreateFileMapping` on Windows) without extra heap allocation.

### 2.2 Inner `TASH` Section Layout (`356`-Byte `FileHeaderV9`)

Header metadata: `magic = 0x48534154` (`"TASH"`), `version = 9`, base `flags = 0x001F`, `v7_flags = 0x0018`, `v8_flags = 0x0003`, `v9_flags = 0x001F`.

| Section | Offset (Bytes) | Size / Count | Encoding & Structural Notes |
|---|---|---|---|
| `fst_blob` | `360` | `2,480,630` B | Dual-FST: Primary FST (`348,291` words) + Overlay FST (`+6,796` words); 38-symbol bitmask + rank-1 superblocks |
| `word_meta` | `2,480,992` | `355,087` x `6` B | `WordMetaV8` (`24`-bit `cand_start`, `cand_count`, `word_len`, `role_flags`) |
| `candidates` | `4,611,520` | `786,517` x `5` B | `WordCandidateV5` (`20`-bit `core_offset`, `4`-bit `ending_id`, `4`-bit `flags`, `12`-bit `log_prob_q`) |
| `core_pool` | `8,544,112` | `128,134` B | 4-bit nibble-packed deduplicated core diacritic sequences (`DIAC_NONE..DIAC_SHADDA_KASRATAN`) |
| `trans_matrix` | `8,672,248` | `129,600` x `int16_t` | First-order `(24 prev_role x 15 prev_end) x (24 curr_role x 15 curr_end)` transition matrix |
| `oov_trees` | `8,931,448` | `616,368` B (`1,275` trees) | Split-BFS compact GBDT (`15` classes, `152,813` nodes, AVX2/NEON batched traversal) |
| `morph_trees` | `9,547,816` | `95,248` B (`384` trees) | Compact 4-byte packed stem morphology GBDT (`12` `MorphClass` classes, `23,424` nodes) |
| `weights` | `9,643,064` | `13` x `int32_t` (`52` B) | `[900, 800, 1475, 1200, 0, 300, 400, 200, 450, 250, 2400, 1000, 400]` |
| `valency` | `9,643,120` | `898,240` B | Sparse 64-bit bitmap + rank-1 superblocks + bit-packed 32-bit `ValencyInfo` (transitivity, next-case pref, syntax odds, `tan_ratio`, `is_gram_fem`) |
| `core_bg` | `10,541,360` | `1,689,024` B (`101,919` entries) | `65,536`-bucket sorted hash table (`key_lo[6]` + `best/alt core_h` + `best/alt bonus`) |
| `v7_weights` | `12,230,384` | `12` x `int32_t` (`48` B) | `[700, 1675, 1900, 950, 800, 900, 925, 0, 300, 6450, 0, 50]` |
| `extra_core` | `12,230,432` | `68,682` B (`2,162` entries) | Sparse bitmap + packed alternate core stem forms across `1,780` multi-reading words |
| `core2_trees` | `12,299,120` | `414,224` B (`410` trees, `103,142` nodes) | Pass-2 `80`-feature Core disambiguation GBDT (`2` classes, branch-and-bound pruned) |
| `v8_weights` | `12,713,344` | `3` x `int32_t` (`12` B) | `[1000, 0, 0]` |
| `neural_irab` | `12,713,360` | `1,777,540` B | `NRAB` v2 binary weights (`1,018,427` trainable params, 64-byte aligned tensors) |
| `v9_weights` | *(inline in hdr)* | `8` x `int32_t` (`32` B) | `[4000, 2200, 800, 1200, 800, 0, 200, 900]` |

---

## 3. `LightningBiIrab` Neural Architecture

`NeuralIrabModel` (`cpp/include/tashkeel/neural_irab.hpp`) runs in $O(L)$ time over chunks of up to `256` tokens (`CHUNK_STRIDE = 224`) with model width `D = 96`:

1. **Hybrid Token Representation (`D = 96`):**
   - **Word Embedding (`D_WORD = 32`):** Vocabulary lookup `wid_to_row_[355,087]` mapping word IDs to `16,384` quantized `int8` rows (`* word_emb_scale_`).
   - **4-Hash Subword Embedding (`D_HASH = 32`):** Sum of 4 morphological n-gram hash lookups over `8,192` `int8` rows (`* hash_emb_scale_`), providing fallback coverage on rare and OOV tokens.
   - **Surface & Syntactic Feature Projection (`D_FEAT = 32`):** Concatenates `48` dense features (candidate priors, distances to clause/sentence boundaries, proclitic/suffix/OOV/feminine/diptote/adjectival/particle flags, and `ValencyInfo` statistics) with `part_emb[32][16]` and `pos_emb[16][16]` (`80` dims total), projected via `FP32 Linear(80 -> 32)` + `ReLU6`.
2. **3-Layer Contextual Backbone (`n_layers = 3`, dilations `1, 2, 4`):**
   - **Local Morphological Block:** `RMSNorm` -> `Dilated Depthwise Conv1D (k = 5, dil in {1, 2, 4})` + `ReLU6` -> Pointwise `QuantLinear(96 -> 96)` + Residual.
   - **Global Syntactic Block (`Bi-GLRU`):** `RMSNorm` -> `glru_in (96 -> 192)` split into `[u_fwd(48), u_bwd(48), g_fwd(48), g_bwd(48)]` -> Forward and backward gated recurrences evaluated directly in `YMM` (`AVX2`) or `Q` (`ARM64 NEON`) registers:
     - `a_t = 0.96 * (0.5 + 0.5 * g_t / (1 + |g_t|))`
     - `h_t = a_t * h_{t-1} + (1 - a_t) * u_t`
     - `y_t = ReLU6(h_t)`
     - Followed by `glru_out (96 -> 96)` + Residual.
   - **Feed-Forward Block:** `RMSNorm` -> `QuantLinear(96 -> 192)` + `ReLU6` -> `QuantLinear(192 -> 96)` + Residual.
3. **Quantization & Tiled SIMD GEMM:**
   - Linear weights are QAT-clamped to `int8` `[-64, 63]` (preventing signed `pmaddubsw` 16-bit overflow on `AVX2` and executing via `vmlal_s16` on `ARM64 NEON`), with precomputed `zp_sum[r] = 128 * sum_k w[r, k]`.
   - Activations are dynamically quantized per token to `uint8` (`x_u8 = round(127 * x / max_abs) + 128`) using `rmsnorm_quantize_u8`.
   - `qlinear_batch_preq` tiles `2 tokens x 4 output rows` simultaneously on AVX2 to eliminate register spilling and reduce weight loads.
4. **Multi-Task Heads & Linear-Chain CRF:**
   - Final `RMSNorm` projects to `end_logp[15]`, `fam_logp[5]`, `tan_logp[2]`, and conditional `pron_logp[4]` (evaluated only when `need_pron` triggers on pronoun-suffix candidates), paired with a learned `15 x 15` `crf_trans` matrix.
