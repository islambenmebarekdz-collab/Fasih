#!/bin/sh
# Builds fasih_sapi_x64.dll and fasih_sapi_x86.dll with zig (pip install ziglang); no Visual Studio needed.
set -e
cd "$(dirname "$0")"
for t in x86_64:x64 x86:x86; do
	python3 -m ziglang c++ -target ${t%%:*}-windows-gnu -shared -O2 -s -std=c++17 -fno-exceptions \
		-o ../fasih_sapi_${t##*:}.dll fasih_sapi.cpp fasih_sapi.def -lole32 -ladvapi32 -luuid
done
rm -f ../*.lib ../*.pdb
