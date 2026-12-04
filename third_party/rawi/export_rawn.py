import sys,struct,torch,numpy as np
HALF=len(sys.argv)>3
sd=torch.load(sys.argv[1],map_location="cpu"); out=open(sys.argv[2],"wb")
V,E=sd["embedding.weight"].shape; H=sd["lstm.weight_hh_l0"].shape[1]; D=sd["value_head.weight"].shape[0]
out.write(b"RAWN"+struct.pack("<6I",2 if HALF else 1,V,E,H,2,D))
w=lambda t: out.write(t.detach().float().contiguous().numpy().astype("<f2" if HALF else "<f4").tobytes())
w(sd["embedding.weight"])
for l in range(2):
    for s in ("","_reverse"):
        w(sd[f"lstm.weight_ih_l{l}{s}"]); w(sd[f"lstm.weight_hh_l{l}{s}"]); w(sd[f"lstm.bias_ih_l{l}{s}"]+sd[f"lstm.bias_hh_l{l}{s}"])
w(sd["presence_head.weight"]); w(sd["presence_head.bias"]); w(sd["value_head.weight"]); w(sd["value_head.bias"])
print(V,E,H,D)
