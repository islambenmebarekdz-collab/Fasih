#pragma once

#include "bit_fst.hpp"
#include "format.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>

namespace tashkeel {

namespace detail {

inline bool pf_read_u8(const uint8_t* src, size_t src_len, size_t& pos, uint8_t& out) {
    if (pos >= src_len) return false;
    out = src[pos++];
    return true;
}

inline bool pf_read_u32(const uint8_t* src, size_t src_len, size_t& pos, uint32_t& out) {
    if (pos > src_len || src_len - pos < 4) return false;
    std::memcpy(&out, src + pos, 4);
    pos += 4;
    return true;
}

inline bool pf_take_span(const uint8_t* src, size_t src_len, size_t& pos, size_t bytes, const uint8_t*& ptr) {
    if (pos > src_len || src_len - pos < bytes) return false;
    ptr = src + pos;
    pos += bytes;
    return true;
}

inline bool pf_build_popcnt_superblocks(
    const uint8_t* bits_bytes, uint32_t bw, uint32_t sb, uint8_t* out_super, size_t sb_bytes) {
    if (static_cast<size_t>(sb) * 4u > sb_bytes) return false;
    uint32_t sum = 0;
    for (uint32_t s = 0; s < sb; ++s) {
        std::memcpy(out_super + static_cast<size_t>(s) * 4u, &sum, 4);
        const uint32_t w0 = s << 2;
        const uint32_t w1 = std::min<uint32_t>(w0 + 4u, bw);
        for (uint32_t w = w0; w < w1; ++w) {
            uint64_t word = 0;
            std::memcpy(&word, bits_bytes + static_cast<size_t>(w) * 8u, 8);
            sum += portable_popcnt64(word);
        }
    }
    const size_t used = static_cast<size_t>(sb) * 4u;
    if (sb_bytes > used) {
        std::memset(out_super + used, 0, sb_bytes - used);
    }
    return true;
}

} // namespace detail

enum TashPrefilterChunkKind : uint8_t {
    TPF_RAW         = 0,
    TPF_WORD_META   = 1,
    TPF_CANDS_V5    = 2,
    TPF_FST_V5      = 3,
    TPF_CORE_BG     = 4,
    TPF_STRIDE_SOA  = 5,
    TPF_VALENCY_V7  = 6,
    TPF_SPARSE_U16  = 7,
};

// Reconstructs the exact uncompressed .tash binary image from a TPF2 pre-filtered stream.
// Lossless and deterministic: sha256/crc32 of reconstructed buffer matches original bit-for-bit.
inline bool unfilter_tash_image(const uint8_t* src, size_t src_len, uint8_t* dst, size_t dst_len) {
    if (!src || !dst || src_len < 12) return false;
    size_t pos = 0;
    uint32_t magic = 0, raw_size = 0, num_chunks = 0;
    if (!detail::pf_read_u32(src, src_len, pos, magic) ||
        !detail::pf_read_u32(src, src_len, pos, raw_size) ||
        !detail::pf_read_u32(src, src_len, pos, num_chunks)) {
        return false;
    }
    if (magic != TASH_PF_MAGIC || raw_size != dst_len) return false;

    std::vector<uint32_t> bucket_off;

    for (uint32_t ci = 0; ci < num_chunks; ++ci) {
        uint8_t kind = 0;
        uint32_t out_off = 0, out_len = 0;
        if (!detail::pf_read_u8(src, src_len, pos, kind) ||
            !detail::pf_read_u32(src, src_len, pos, out_off) ||
            !detail::pf_read_u32(src, src_len, pos, out_len)) {
            return false;
        }
        if (out_off > dst_len || out_len > dst_len - out_off) return false;
        uint8_t* out = dst + out_off;

        switch (kind) {
            case TPF_RAW: {
                const uint8_t* p = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, out_len, p)) return false;
                if (out_len > 0) std::memcpy(out, p, out_len);
                break;
            }
            case TPF_WORD_META: {
                uint32_t count = 0;
                if (!detail::pf_read_u32(src, src_len, pos, count)) return false;
                if (static_cast<uint64_t>(count) * 6u != out_len) return false;
                const uint8_t* cc = nullptr;
                const uint8_t* wl = nullptr;
                const uint8_t* rf = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, count, cc) ||
                    !detail::pf_take_span(src, src_len, pos, count, wl) ||
                    !detail::pf_take_span(src, src_len, pos, count, rf)) {
                    return false;
                }
                uint32_t acc = 0;
                for (uint32_t i = 0; i < count; ++i) {
                    uint8_t* row = out + static_cast<size_t>(i) * 6u;
                    row[0] = static_cast<uint8_t>(acc & 0xFFu);
                    row[1] = static_cast<uint8_t>((acc >> 8) & 0xFFu);
                    row[2] = static_cast<uint8_t>((acc >> 16) & 0xFFu);
                    row[3] = cc[i];
                    row[4] = wl[i];
                    row[5] = rf[i];
                    acc += cc[i];
                }
                break;
            }
            case TPF_CANDS_V5: {
                uint32_t count = 0;
                if (!detail::pf_read_u32(src, src_len, pos, count)) return false;
                if (static_cast<uint64_t>(count) * 5u != out_len) return false;
                const uint8_t* b0 = nullptr;
                const uint8_t* b1 = nullptr;
                const uint8_t* co2 = nullptr;
                const uint8_t* ef = nullptr;
                const uint8_t* lp0 = nullptr;
                const uint8_t* lp1 = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, count, b0) ||
                    !detail::pf_take_span(src, src_len, pos, count, b1) ||
                    !detail::pf_take_span(src, src_len, pos, count, co2) ||
                    !detail::pf_take_span(src, src_len, pos, count, ef) ||
                    !detail::pf_take_span(src, src_len, pos, count, lp0) ||
                    !detail::pf_take_span(src, src_len, pos, count, lp1)) {
                    return false;
                }
                for (uint32_t i = 0; i < count; ++i) {
                    uint8_t* row = out + static_cast<size_t>(i) * 5u;
                    row[0] = b0[i];
                    row[1] = b1[i];
                    row[2] = static_cast<uint8_t>((co2[i] & 0x0Fu) | ((ef[i] & 0x0Fu) << 4));
                    row[3] = static_cast<uint8_t>((ef[i] >> 4) | ((lp0[i] & 0x0Fu) << 4));
                    row[4] = static_cast<uint8_t>((lp0[i] >> 4) | ((lp1[i] & 0x0Fu) << 4));
                }
                break;
            }
            case TPF_FST_V5: {
                if (out_len < sizeof(FstV5Header)) return false;
                const uint8_t* hdr_p = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, sizeof(FstV5Header), hdr_p)) return false;
                FstV5Header fh{};
                std::memcpy(&fh, hdr_p, sizeof(FstV5Header));
                const uint64_t bw_b = static_cast<uint64_t>(fh.bitmap_words) * 8u;
                const uint64_t sb_b = ((static_cast<uint64_t>(fh.super_blocks) * 4u) + 7u) & ~uint64_t(7u);
                const uint64_t in_b = static_cast<uint64_t>(fh.num_internal) * 8u;
                const uint64_t hdr_off = (sizeof(FstV5Header) + 7u) & ~size_t(7u);
                if (hdr_off + 2u * bw_b + 2u * sb_b + in_b + fh.tails_bytes != out_len) return false;

                const uint8_t* is_term_b = nullptr;
                const uint8_t* has_ch_b = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, static_cast<size_t>(bw_b), is_term_b) ||
                    !detail::pf_take_span(src, src_len, pos, static_cast<size_t>(bw_b), has_ch_b)) {
                    return false;
                }
                const uint32_t ni = fh.num_internal;
                const uint8_t* pl[9]{};
                for (int k = 0; k < 9; ++k) {
                    if (!detail::pf_take_span(src, src_len, pos, ni, pl[k])) return false;
                }
                const uint8_t* tails_p = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, fh.tails_bytes, tails_p)) return false;

                std::memcpy(out, hdr_p, sizeof(FstV5Header));
                if (hdr_off > sizeof(FstV5Header)) {
                    std::memset(out + sizeof(FstV5Header), 0, hdr_off - sizeof(FstV5Header));
                }
                size_t woff = hdr_off;
                if (bw_b > 0) std::memcpy(out + woff, is_term_b, static_cast<size_t>(bw_b));
                woff += static_cast<size_t>(bw_b);
                if (!detail::pf_build_popcnt_superblocks(is_term_b, fh.bitmap_words, fh.super_blocks,
                                                         out + woff, static_cast<size_t>(sb_b))) {
                    return false;
                }
                woff += static_cast<size_t>(sb_b);
                if (bw_b > 0) std::memcpy(out + woff, has_ch_b, static_cast<size_t>(bw_b));
                woff += static_cast<size_t>(bw_b);
                if (!detail::pf_build_popcnt_superblocks(has_ch_b, fh.bitmap_words, fh.super_blocks,
                                                         out + woff, static_cast<size_t>(sb_b))) {
                    return false;
                }
                woff += static_cast<size_t>(sb_b);

                uint32_t prev_fc = 0;
                uint32_t prev_to = 0;
                for (uint32_t i = 0; i < ni; ++i) {
                    const uint64_t mask = static_cast<uint64_t>(pl[0][i]) |
                                          (static_cast<uint64_t>(pl[1][i]) << 8) |
                                          (static_cast<uint64_t>(pl[2][i]) << 16) |
                                          (static_cast<uint64_t>(pl[3][i]) << 24) |
                                          (static_cast<uint64_t>(pl[4][i] & 0x3Fu) << 32);
                    const uint32_t d = static_cast<uint32_t>(pl[5][i]) |
                                       (static_cast<uint32_t>(pl[6][i]) << 8) |
                                       (static_cast<uint32_t>(pl[7][i]) << 16) |
                                       (static_cast<uint32_t>(pl[8][i] & 0x03u) << 24);
                    uint32_t hi = 0;
                    if (mask != 0) {
                        prev_fc = (prev_fc + d) & 0x3FFFFFFu;
                        hi = prev_fc;
                    } else {
                        prev_to = (prev_to + d) & 0x3FFFFFFu;
                        hi = prev_to;
                    }
                    const uint64_t node = mask | (static_cast<uint64_t>(hi) << 38);
                    std::memcpy(out + woff + static_cast<size_t>(i) * 8u, &node, 8);
                }
                woff += static_cast<size_t>(in_b);
                if (fh.tails_bytes > 0) std::memcpy(out + woff, tails_p, fh.tails_bytes);
                break;
            }
            case TPF_CORE_BG: {
                uint32_t nb = 0, ne = 0;
                if (!detail::pf_read_u32(src, src_len, pos, nb) ||
                    !detail::pf_read_u32(src, src_len, pos, ne)) {
                    return false;
                }
                const uint64_t expected_len = 8ull + static_cast<uint64_t>(nb + 1u) * 4u + static_cast<uint64_t>(ne) * 14u;
                if (expected_len != out_len) return false;
                const uint8_t* b_cnts = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, nb, b_cnts)) return false;
                const uint8_t* pl[14]{};
                for (int k = 0; k < 14; ++k) {
                    if (!detail::pf_take_span(src, src_len, pos, ne, pl[k])) return false;
                }
                std::memcpy(out, &nb, 4);
                std::memcpy(out + 4, &ne, 4);
                bucket_off.resize(static_cast<size_t>(nb) + 1u);
                uint32_t acc = 0;
                for (uint32_t bi = 0; bi < nb; ++bi) {
                    bucket_off[bi] = acc;
                    acc += b_cnts[bi];
                }
                bucket_off[nb] = acc;
                if (acc != ne) return false;
                std::memcpy(out + 8, bucket_off.data(), (static_cast<size_t>(nb) + 1u) * 4u);
                uint8_t* entries = out + 8u + (static_cast<size_t>(nb) + 1u) * 4u;
                for (uint32_t bi = 0; bi < nb; ++bi) {
                    uint64_t prev_k = 0;
                    const uint32_t s = bucket_off[bi];
                    const uint32_t e = bucket_off[bi + 1];
                    for (uint32_t ei = s; ei < e; ++ei) {
                        const uint64_t dk = static_cast<uint64_t>(pl[0][ei]) |
                                            (static_cast<uint64_t>(pl[1][ei]) << 8) |
                                            (static_cast<uint64_t>(pl[2][ei]) << 16) |
                                            (static_cast<uint64_t>(pl[3][ei]) << 24) |
                                            (static_cast<uint64_t>(pl[4][ei]) << 32) |
                                            (static_cast<uint64_t>(pl[5][ei]) << 40);
                        prev_k = (prev_k + dk) & 0xFFFFFFFFFFFFULL;
                        uint8_t* row = entries + static_cast<size_t>(ei) * 14u;
                        for (int b = 0; b < 6; ++b) row[b] = static_cast<uint8_t>((prev_k >> (b * 8)) & 0xFFu);
                        for (int f = 0; f < 8; ++f) row[6 + f] = pl[6 + f][ei];
                    }
                }
                break;
            }
            case TPF_STRIDE_SOA: {
                uint8_t stride = 0;
                uint32_t count = 0;
                if (!detail::pf_read_u8(src, src_len, pos, stride) ||
                    !detail::pf_read_u32(src, src_len, pos, count)) {
                    return false;
                }
                if (stride == 0 || stride > 32 || static_cast<uint64_t>(count) * stride != out_len) return false;
                const uint8_t* pl[32]{};
                for (uint8_t k = 0; k < stride; ++k) {
                    if (!detail::pf_take_span(src, src_len, pos, count, pl[k])) return false;
                }
                if (stride == 2) {
                    const uint8_t* p0 = pl[0];
                    const uint8_t* p1 = pl[1];
                    for (uint32_t i = 0; i < count; ++i) {
                        out[static_cast<size_t>(i) * 2u + 0u] = p0[i];
                        out[static_cast<size_t>(i) * 2u + 1u] = p1[i];
                    }
                } else if (stride == 4) {
                    const uint8_t* p0 = pl[0];
                    const uint8_t* p1 = pl[1];
                    const uint8_t* p2 = pl[2];
                    const uint8_t* p3 = pl[3];
                    for (uint32_t i = 0; i < count; ++i) {
                        const size_t base_i = static_cast<size_t>(i) * 4u;
                        out[base_i + 0u] = p0[i];
                        out[base_i + 1u] = p1[i];
                        out[base_i + 2u] = p2[i];
                        out[base_i + 3u] = p3[i];
                    }
                } else {
                    for (uint32_t i = 0; i < count; ++i) {
                        uint8_t* row = out + static_cast<size_t>(i) * stride;
                        for (uint8_t k = 0; k < stride; ++k) row[k] = pl[k][i];
                    }
                }
                break;
            }
            case TPF_VALENCY_V7: {
                if (out_len < sizeof(CompactValencyHeader)) return false;
                const uint8_t* hdr_p = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, sizeof(CompactValencyHeader), hdr_p)) return false;
                CompactValencyHeader vh{};
                std::memcpy(&vh, hdr_p, sizeof(CompactValencyHeader));
                const uint64_t bw_b = static_cast<uint64_t>(vh.bitmap_words) * 8u;
                const uint64_t sb_b = ((static_cast<uint64_t>(vh.super_blocks) * 4u) + 7u) & ~uint64_t(7u);
                const uint64_t hdr_off = sizeof(CompactValencyHeader);
                if (hdr_off + bw_b + sb_b > out_len) return false;
                const size_t rem_bytes = out_len - static_cast<size_t>(hdr_off + bw_b + sb_b);
                const uint8_t* bits_p = nullptr;
                const uint8_t* rem_p = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, static_cast<size_t>(bw_b), bits_p) ||
                    !detail::pf_take_span(src, src_len, pos, rem_bytes, rem_p)) {
                    return false;
                }
                std::memcpy(out, hdr_p, hdr_off);
                if (bw_b > 0) std::memcpy(out + hdr_off, bits_p, static_cast<size_t>(bw_b));
                if (!detail::pf_build_popcnt_superblocks(bits_p, vh.bitmap_words, vh.super_blocks,
                                                         out + hdr_off + bw_b, static_cast<size_t>(sb_b))) {
                    return false;
                }
                if (rem_bytes > 0) std::memcpy(out + hdr_off + bw_b + sb_b, rem_p, rem_bytes);
                break;
            }
            case TPF_SPARSE_U16: {
                uint32_t count = 0, nnz = 0, vbytes = 0;
                if (!detail::pf_read_u32(src, src_len, pos, count) ||
                    !detail::pf_read_u32(src, src_len, pos, nnz) ||
                    !detail::pf_read_u32(src, src_len, pos, vbytes)) {
                    return false;
                }
                if (static_cast<uint64_t>(count) * 2u != out_len || nnz > count) return false;
                const uint8_t* vp = nullptr;
                const uint8_t* r_lo = nullptr;
                const uint8_t* r_hi = nullptr;
                if (!detail::pf_take_span(src, src_len, pos, vbytes, vp) ||
                    !detail::pf_take_span(src, src_len, pos, nnz, r_lo) ||
                    !detail::pf_take_span(src, src_len, pos, nnz, r_hi)) {
                    return false;
                }
                if (out_len > 0) std::memset(out, 0, out_len);
                uint32_t vpos = 0;
                uint32_t idx = 0;
                for (uint32_t j = 0; j < nnz; ++j) {
                    uint32_t d = 0;
                    uint32_t shift = 0;
                    while (true) {
                        if (vpos >= vbytes || shift >= 32) return false;
                        const uint8_t byte = vp[vpos++];
                        d |= static_cast<uint32_t>(byte & 0x7Fu) << shift;
                        if ((byte & 0x80u) == 0) break;
                        shift += 7;
                    }
                    idx += d;
                    if (idx >= count) return false;
                    out[static_cast<size_t>(idx) * 2u + 0u] = r_lo[j];
                    out[static_cast<size_t>(idx) * 2u + 1u] = r_hi[j];
                }
                if (vpos != vbytes) return false;
                break;
            }
            default:
                return false;
        }
    }

    return pos == src_len;
}

} // namespace tashkeel
