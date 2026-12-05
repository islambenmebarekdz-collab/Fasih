#!/bin/bash
# build_trainer_tools.sh: the Windows programs the voice trainer in the add-on needs (third_party/trainer-win-x64):
# RHVoice-make-hts-labels.exe (labels from text, links to the add-on's libRHVoice_core.dll), fasih-us-encode.exe and
# fasih-us-usage.exe (premium voices). Needs the Windows engine build of unit/build_engine.sh "" windows (zig).
set -e
REPO=$(cd "$(dirname "$0")/.." && pwd)
RH=${RH:-$REPO/build/rhvoice}; O=${OPUS:-$REPO/build/opus}; OUT=$REPO/third_party/trainer-win-x64
Z=$(dirname "$(grep "CMAKE_C_COMPILER " "$RH/bw/tc.cmake" | awk '{print $2}' | tr -d ')')")
mkdir -p "$OUT"
cd "$RH/bw/src/core"
FL=$(grep "^CXX_FLAGS" CMakeFiles/RHVoice_core.dir/flags.make | sed 's/CXX_FLAGS = //')
INC=$(grep "CXX_INCLUDES" CMakeFiles/RHVoice_core.dir/flags.make | sed 's/CXX_INCLUDES = //')
# RHVoice's own build skips the label maker with MinGW + Clang (an unwinding error with its toolchain); zig links it fine
"$Z/zc++" $FL $INC -I"$RH/src/third-party/tclap" -O2 -std=gnu++17 -o "$OUT/RHVoice-make-hts-labels.exe" "$RH/src/utils/make-hts-labels.cpp" libRHVoice_core.dll.a 2>/dev/null
cd "$REPO/unit"
T=$(mktemp -d)
"$Z/zcc" -O2 -c -o "$T/miniz.o" src/miniz/miniz.c
"$Z/zc++" -O2 -std=c++17 -I"$O/include" -o "$OUT/fasih-us-encode.exe" src/us_encode.cpp "$O/bwin/libopus.a"
"$Z/zc++" -O2 -std=c++17 -DFASIH_US_OPUS -Isrc -I"$O/include" -o "$OUT/fasih-us-usage.exe" src/us_usage.cpp src/us_core.cpp src/us_vocoder.cpp "$T/miniz.o" "$O/bwin/libopus.a"
rm -rf "$T" "$OUT"/*.pdb
ls -la "$OUT"
