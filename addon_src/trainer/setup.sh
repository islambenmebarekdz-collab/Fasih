#!/bin/bash
# Fasih voice trainer: prepares the FasihTrainer Linux system (WSL) once. Run as root by the NVDA add-on
# (Tools > Fasih > Train a voice): setup.sh FASIH_VERSION
# Every step is skipped when it is already done, so running it again continues an interrupted setup or updates the code.
# The add-on reads the lines that start with "STEP" (and "DETAIL") to show where the setup is.
set -euo pipefail
VER=${1:-main}
F=/opt/fasih
mkdir -p "$F"
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 LANG=C.UTF-8
step() { echo "STEP $1 $2"; }

step 1 "system packages (compiler, Python, git)"
if [ ! -e "$F/.packages" ]; then
  # WSL's own resolver can be missing in a freshly imported system
  grep -q nameserver /etc/resolv.conf 2>/dev/null || echo "nameserver 1.1.1.1" > /etc/resolv.conf
  apt-get update -q
  apt-get install -y -q --no-install-recommends python3 python3-venv python3-dev g++ make cmake git curl ca-certificates \
    foma xz-utils pkg-config file 2>&1 | grep -E "^(Unpacking|Setting up)" | sed 's/^/DETAIL /' || true
  apt-get clean
  command -v g++ >/dev/null && command -v cmake >/dev/null && command -v foma >/dev/null
  touch "$F/.packages"
fi

step 2 "Python libraries (numpy, scipy, numba, pyworld...)"
if [ ! -e "$F/.python" ]; then
  [ -x "$F/venv/bin/python3" ] || python3 -m venv "$F/venv"
  PIP="$F/venv/bin/pip install -q --no-cache-dir"
  $PIP --upgrade pip
  # pyworld still imports pkg_resources, which newer setuptools no longer has
  $PIP numpy scipy scikit-learn numba soundfile soxr cython "setuptools<81"
  $PIP pyworld pysptk
  "$F/venv/bin/python3" -c "import numpy, scipy, sklearn, numba, pyworld, pysptk, soundfile, soxr"
  touch "$F/.python"
fi

step 3 "Fasih's training tools ($VER)"
if [ "$(cat "$F/.code" 2>/dev/null)" != "$VER" ]; then
  rm -rf "$F/code.new" && mkdir -p "$F/code.new"
  ok=""
  for url in "https://github.com/riadassoum/Fasih/archive/refs/tags/v$VER.tar.gz" "https://github.com/riadassoum/Fasih/archive/refs/heads/main.tar.gz"; do
    echo "DETAIL downloading $url"
    if curl -fsSL --retry 3 "$url" | tar -xz -C "$F/code.new" --strip-components=1; then ok=$url; break; fi
    rm -rf "$F/code.new" && mkdir -p "$F/code.new"
  done
  [ -n "$ok" ] || { echo "ERROR the training tools could not be downloaded"; exit 1; }
  [ -s "$F/code.new/train_compact_voice.sh" ] || { echo "ERROR the download has no training scripts"; exit 1; }
  # keep the engine already built, it does not depend on the scripts
  if [ -d "$F/code/build" ]; then mv "$F/code/build" "$F/code.new/build"; fi
  rm -rf "$F/code" && mv "$F/code.new" "$F/code"
  find "$F/code" -name "*.sh" -exec chmod +x {} +
  chmod -R u+x "$F/code/unit/bin" 2>/dev/null || true
  echo "$VER" > "$F/.code"
  rm -f "$F/.engine"
fi

step 4 "the speech engine and its training tools (this takes a while)"
if [ ! -e "$F/.engine" ]; then
  export PATH="$F/venv/bin:$PATH"
  (cd "$F/code" && bash unit/build_engine.sh 2>&1 | sed 's/^/DETAIL /')
  B="$F/code/build/rhvoice/b/src"
  [ -x "$B/utils/RHVoice-make-hts-labels" ] && [ -e "$B/lib/libRHVoice.so" ] || { echo "ERROR the engine was not built"; exit 1; }
  touch "$F/.engine"
fi

echo "$VER" > "$F/ready"
echo "STEP 5 ready"
