#!/usr/bin/env zsh
#
# bake_folder.zsh — pick a folder of Sony .ARW files and bake them into
# Canon-look DNGs, with a progress bar. Output goes to a "baked" folder next
# to the chosen input folder.
#
# Usage:
#   ./bake_folder.zsh                 # opens a folder picker
#   ./bake_folder.zsh /path/to/shoot  # skip the picker (use this folder)
#
emulate -L zsh
setopt null_glob extended_glob

# Run from the project dir so main.py and .venv resolve regardless of cwd.
cd "${0:A:h}"

# --- 1) activate the uv environment ----------------------------------------
if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. Install it, then re-run:"
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh   (macOS or Linux)"
  echo "  or on macOS:  brew install uv"
  exit 1
fi

# Rebuild the venv if it's missing, or was built on a different OS/arch
# (e.g. this folder was copied from Linux to a Mac -- a Linux .venv can't run).
if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -c '' >/dev/null 2>&1; then
  [[ -e .venv ]] && { echo "Rebuilding environment for this machine..."; rm -rf .venv; }
  uv sync || { echo "uv sync failed."; exit 1; }
fi
source .venv/bin/activate

cleanup() { deactivate 2>/dev/null; }
trap cleanup EXIT INT TERM

# --- 2) choose the input folder --------------------------------------------
pick_folder() {
  if [[ "$OSTYPE" == darwin* ]]; then
    # Native macOS folder picker -- no installs needed.
    osascript -e 'try' \
              -e 'POSIX path of (choose folder with prompt "Choose a folder of Sony .ARW files")' \
              -e 'end try' 2>/dev/null
  elif command -v zenity >/dev/null 2>&1; then
    zenity --file-selection --directory \
           --title="Choose a folder of Sony .ARW files" 2>/dev/null
  elif command -v kdialog >/dev/null 2>&1; then
    kdialog --getexistingdirectory "$HOME" 2>/dev/null
  elif command -v yad >/dev/null 2>&1; then
    yad --file --directory \
        --title="Choose a folder of Sony .ARW files" 2>/dev/null
  else
    # No dialog utility: use Python's built-in tkinter picker.
    python - <<'PY' 2>/dev/null
import tkinter as tk
from tkinter import filedialog
root = tk.Tk(); root.withdraw()
print(filedialog.askdirectory(title="Choose a folder of Sony .ARW files") or "")
PY
  fi
}

if [[ -n "$1" ]]; then
  INPUT_DIR=$1
else
  echo "Opening folder picker..."
  INPUT_DIR=$(pick_folder)
  # If the GUI failed or was cancelled, allow typing a path in the terminal.
  if [[ -z "$INPUT_DIR" ]]; then
    print -n "No folder picked. Type a path (or press Enter to cancel): "
    read -r INPUT_DIR
  fi
fi

INPUT_DIR=${INPUT_DIR%/}
if [[ -z "$INPUT_DIR" || ! -d "$INPUT_DIR" ]]; then
  echo "No valid folder selected. Exiting."
  exit 1
fi

# --- 3) bake (parallel, with a progress bar) -------------------------------
# Output folder sits next to the input folder, named "<input>_baked".
# e.g. .../input  ->  .../input_baked
BAKED_DIR="${INPUT_DIR:h}/${INPUT_DIR:t}_baked"

echo "  from: $INPUT_DIR"
echo "  to:   $BAKED_DIR"
echo

# Python does the globbing, parallel baking, and progress bar.
# Override parallelism with:  JOBS=4 ./bake_folder.zsh
python main.py bake "$INPUT_DIR" "$BAKED_DIR" ${JOBS:+--jobs $JOBS}
rc=$?

# --- 4) deactivate (via trap) and exit -------------------------------------
exit $rc
