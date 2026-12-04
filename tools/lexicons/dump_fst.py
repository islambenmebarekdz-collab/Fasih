"""List every (input, output) path of an acyclic RHVoice .fst (the lexicons): usage dump_fst.py in.fst out.tsv"""
import struct, sys
sys.setrecursionlimit(100000)
d = open(sys.argv[1], "rb").read(); o = 0
n, = struct.unpack_from(">H", d, o); o += 2
sym = {0: "", 1: "?"}
for i in range(n):
    l = d[o]; o += 1; sym[i + 2] = d[o:o + l].decode(); o += l
ns, = struct.unpack_from(">I", d, o); o += 4
final, arcs = [], []
for s in range(ns):
    f, na = struct.unpack_from(">BI", d, o); o += 5
    a = [struct.unpack_from(">IHH", d, o + 8 * k) for k in range(na)]; o += 8 * na
    final.append(f); arcs.append(a)
out = open(sys.argv[2], "w", encoding="utf-8")
stack = [(0, "", ())]
count = 0
while stack:
    s, i, ph = stack.pop()
    if final[s]:
        out.write(i + "\t" + " ".join(ph) + "\n"); count += 1
    for dest, isy, osy in arcs[s]:
        stack.append((dest, i + sym[isy], ph + ((sym[osy],) if osy else ())))
print(count, "paths", file=sys.stderr)
