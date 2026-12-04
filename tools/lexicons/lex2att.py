"""word<TAB>phones lexicon -> AT&T transducer (a letter trie, the phones on an epsilon path after the last letter),
for RHVoice's att2bin. usage: lex2att.py lexicon.tsv out.att"""
import sys
states, arcs, finals, trie = 1, [], [], {}
lex = {}
for line in open(sys.argv[1], encoding="utf-8"):
    w, p = line.rstrip("\n").split("\t")
    lex.setdefault(w, p.split())
for word in sorted(lex):
    node, s = trie, 0
    for ch in word:
        if ch not in node:
            node[ch] = [states, {}]; arcs.append((s, states, ch, "@0@")); states += 1
        s, node = node[ch][0], node[ch][1]
    prev = s
    for p in lex[word]:
        arcs.append((prev, states, "@0@", p)); prev = states; states += 1
    finals.append(prev)
with open(sys.argv[2], "w", encoding="utf-8") as f:
    for a in arcs: f.write("%d\t%d\t%s\t%s\n" % a)
    for s in finals: f.write("%d\n" % s)
print(len(lex), "words", states, "states", file=sys.stderr)
