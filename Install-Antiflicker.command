#!/bin/zsh
set -eu

cd -- "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [[ $OSTYPE != darwin* ]]; then
  print -u2 'This installer is for macOS. See README.md for Linux setup.'
  exit 1
fi

if ! xcode-select -p >/dev/null 2>&1; then
  print 'Install the Apple Command Line Tools in the dialog that opens.'
  print 'When Apple finishes, double-click Install-Antiflicker.command again.'
  xcode-select --install
  exit 0
fi

if ! command -v brew >/dev/null 2>&1; then
  print 'Homebrew is needed to install missing dependencies.'
  print 'The official Homebrew installer will show what it needs and ask you to confirm.'
  temp_file=$(mktemp -t antiflicker-homebrew)
  trap 'rm -f -- "$temp_file"' EXIT
  curl --fail --silent --show-error --location \
    https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh \
    --output "$temp_file"
  /bin/bash "$temp_file"
  rehash
fi

packages=()
if ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' 2>/dev/null; then
  packages+=(python)
fi
if ! command -v ffprobe >/dev/null 2>&1 ||
   ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264; then
  packages+=(ffmpeg)
fi
if (( ${#packages[@]} )); then
  brew install "${packages[@]}"
  rehash
fi

if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt

print 'Installation complete. Opening Antiflicker…'
print 'Next time, double-click Lancer-Antiflicker.command to start it.'
./Lancer-Antiflicker.command
