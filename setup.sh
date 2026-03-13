#!/bin/bash
# ============================================================
# Startaicore — Termux Setup (Samsung S24 Ultra / Android)
# Verified working: no sudo, pkg only, no pip upgrade
# ============================================================

set -e
echo ""
echo "╔══════════════════════════════════════════════════╗"
echo "║     STARTAICORE — TERMUX SETUP                  ║"
echo "╚══════════════════════════════════════════════════╝"
echo ""

SDIR="$HOME/startaicore"
MODELS_DIR="$HOME/models"
CODEY_DIR="$HOME/codey-v2"
LLAMA_DIR="$HOME/llama.cpp"

# ── Step 1: Termux packages ───────────────────────────────
echo "[1/6] Installing Termux packages..."
pkg update -y -q 2>/dev/null || true
pkg upgrade -y -q 2>/dev/null || true
pkg install -y python git cmake make clang wget curl cronie
echo "  ✓ Termux packages done"

# ── Step 2: Python packages ───────────────────────────────
# NOTE: Do NOT upgrade pip — forbidden in Termux
# Do NOT use --break-system-packages — not needed here
echo "[2/6] Installing Python packages..."
pip install beautifulsoup4 requests 2>/dev/null || \
  echo "  ⚠ Some packages failed — core system will still work"
echo "  ✓ Python packages done"

# ── Step 3: Create all directories ────────────────────────
echo "[3/6] Creating directories..."
mkdir -p "$MODELS_DIR"
mkdir -p "$HOME/startaicore_workspace"
mkdir -p "$SDIR"/{roles,agents,memory,tools,shared,agent_scripts,business,logs/agents,human_tasks,research/cache,memory/agent_states}
touch "$SDIR/shared/__init__.py"
touch "$SDIR/agent_scripts/.keep"
echo "  ✓ Directories done"

# ── Step 4: Clone / update Codey-v2 ──────────────────────
echo "[4/6] Setting up Codey-v2..."
if [ ! -d "$CODEY_DIR/.git" ]; then
  echo "  Cloning Codey-v2..."
  git clone --depth 1 https://github.com/Ishabdullah/Codey-v2 "$CODEY_DIR"
else
  echo "  Updating Codey-v2..."
  cd "$CODEY_DIR" && git pull -q && cd - > /dev/null
fi
# Make binaries executable — find whichever names exist
for bin in codey2 codeyd2 codey-v2 codeyd-v2; do
  [ -f "$CODEY_DIR/$bin" ] && chmod +x "$CODEY_DIR/$bin" && echo "  ✓ chmod +x $bin"
done
# Install Codey's own deps if requirements.txt exists
if [ -f "$CODEY_DIR/requirements.txt" ]; then
  pip install -r "$CODEY_DIR/requirements.txt" 2>/dev/null || true
fi
echo "  ✓ Codey-v2 done at $CODEY_DIR"

# ── Step 5: Build llama.cpp ───────────────────────────────
echo "[5/6] Building llama.cpp (this takes 10-20 min on first run)..."
LLAMA_BIN="$LLAMA_DIR/build/bin/llama-cli"
if [ -f "$LLAMA_BIN" ]; then
  echo "  ✓ llama.cpp already built — skipping"
else
  if [ ! -d "$LLAMA_DIR/.git" ]; then
    git clone --depth 1 https://github.com/ggerganov/llama.cpp "$LLAMA_DIR"
  fi
  cd "$LLAMA_DIR"
  # Plain cmake — no BLAS flags (they break on some Termux setups)
  cmake -B build
  cmake --build build --config Release -j$(nproc 2>/dev/null || echo 4)
  cd - > /dev/null
  if [ -f "$LLAMA_BIN" ]; then
    echo "  ✓ llama.cpp built at $LLAMA_BIN"
  else
    echo "  ✗ Build may have failed — check $LLAMA_DIR/build/bin/"
  fi
fi

# ── Step 6: PATH + aliases ────────────────────────────────
echo "[6/6] Setting up PATH and aliases..."
BASHRC="$HOME/.bashrc"

add_to_path() {
  grep -qF "PATH.*$1" "$BASHRC" 2>/dev/null || \
    echo "export PATH=\"\$PATH:$1\"" >> "$BASHRC"
}

add_to_path "$CODEY_DIR"
add_to_path "$LLAMA_DIR/build/bin"

grep -q "alias startaicore" "$BASHRC" 2>/dev/null || \
  echo "alias startaicore='python3 \$HOME/startaicore/controller.py'" >> "$BASHRC"

# Apply to current session
export PATH="$PATH:$CODEY_DIR:$LLAMA_DIR/build/bin"

echo "  ✓ PATH and alias set"

# ── Done ──────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  SETUP COMPLETE                                          ║"
echo "║                                                          ║"
echo "║  NEXT STEPS:                                             ║"
echo "║                                                          ║"
echo "║  1. Download your reasoning model (~2.5GB):              ║"
echo "║     wget -P ~/models/ https://huggingface.co/Qwen/       ║"
echo "║     Qwen3-4B-GGUF/resolve/main/                         ║"
echo "║     Qwen3-4B-Instruct-2507-Q4_K_M.gguf                  ║"
echo "║                                                          ║"
echo "║  2. Download the Codey coding model (~4.7GB):            ║"
echo "║     wget -P ~/models/ https://huggingface.co/Qwen/       ║"
echo "║     Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/        ║"
echo "║     qwen2.5-coder-7b-instruct-q4_k_m.gguf               ║"
echo "║                                                          ║"
echo "║  3. Reload your shell:                                   ║"
echo "║     source ~/.bashrc                                     ║"
echo "║                                                          ║"
echo "║  4. Start Codey daemon:                                  ║"
echo "║     codeyd2 start                                        ║"
echo "║     codey2 status                                        ║"
echo "║                                                          ║"
echo "║  5. Run Startaicore:                                     ║"
echo "║     startaicore 'I want a dropshipping business'         ║"
echo "║     startaicore 'test' --dry-run   (no models needed)   ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
echo "Run: source ~/.bashrc"
