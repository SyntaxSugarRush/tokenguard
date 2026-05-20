#!/bin/bash
# TokenGuard v2 — One-command installer
set -e

echo "========================================="
echo "  TokenGuard v2 Installer"
echo "========================================="

INSTALL_DIR="$HOME/tokenguard"
CONFIG_DIR="$HOME/.tokenguard"

# Check Python
PYTHON=$(command -v python3)
if [ -z "$PYTHON" ]; then
    echo "ERROR: python3 not found"
    exit 1
fi
echo "[OK] Python: $PYTHON ($($PYTHON --version))"

# Check pip
PIP=$(command -v pip3)
if [ -z "$PIP" ]; then
    echo "ERROR: pip3 not found"
    exit 1
fi

# Install dependencies
echo "[...] Installing Python dependencies..."
$PIP install --user pyyaml fastapi uvicorn httpx 2>&1 | tail -3

# Optional: tiktoken for accurate token counting
echo "[...] Installing tiktoken (optional, for accurate token counting)..."
$PIP install --user tiktoken 2>&1 | tail -2 || echo "[WARN] tiktoken install failed, will use chars//4 fallback"

# Create directories
mkdir -p "$CONFIG_DIR"
mkdir -p "$INSTALL_DIR"

# Copy files if not already in place
if [ "$PWD" != "$INSTALL_DIR" ]; then
    echo "[...] Copying files to $INSTALL_DIR..."
    cp -r tokenguard/ "$INSTALL_DIR/" 2>/dev/null || true
    cp -r skills/ "$INSTALL_DIR/" 2>/dev/null || true
    cp -r mcp/ "$INSTALL_DIR/" 2>/dev/null || true
    cp -r config/ "$INSTALL_DIR/" 2>/dev/null || true
fi

# Install default config if not present
if [ ! -f "$CONFIG_DIR/config.yaml" ]; then
    echo "[...] Installing default config..."
    cp "$INSTALL_DIR/config/tokenguard.yaml" "$CONFIG_DIR/config.yaml"
    echo "[OK] Config installed at $CONFIG_DIR/config.yaml"
else
    echo "[OK] Config already exists at $CONFIG_DIR/config.yaml"
fi

# Create .env template if not present
if [ ! -f "$CONFIG_DIR/.env" ]; then
    cat > "$CONFIG_DIR/.env" << 'ENVEOF'
# TokenGuard API Keys
# Uncomment and fill in the keys you need:

# OPENROUTER_API_KEY=sk-or-v1-...
# OLLAMA_API_KEY=...
# GROQ_API_KEY=gsk_...
# GOOGLE_API_KEY=AIza...
# OPENAI_API_KEY=sk-...
ENVEOF
    echo "[OK] Created .env template at $CONFIG_DIR/.env"
fi

# Create CLI symlink
TOKENGUARD_BIN="$HOME/.local/bin/tokenguard"
mkdir -p "$HOME/.local/bin"
cat > "$TOKENGUARD_BIN" << EOF
#!/bin/bash
export PYTHONPATH="$INSTALL_DIR:\$PYTHONPATH"
exec $PYTHON -m tokenguard.cli "\$@"
EOF
chmod +x "$TOKENGUARD_BIN"

# Ensure ~/.local/bin is in PATH
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
    echo "[OK] Added ~/.local/bin to PATH in .bashrc"
fi

echo ""
echo "========================================="
echo "  Installation Complete!"
echo "========================================="
echo ""
echo "Next steps:"
echo "  1. Add API keys to $CONFIG_DIR/.env"
echo "  2. Start the proxy: tokenguard start"
echo "  3. Check status:   tokenguard status"
echo ""
echo "Integration:"
echo "  HTTP Proxy: http://localhost:9100/v1"
echo "  MCP Config: $INSTALL_DIR/mcp/mcp-config.json"
echo "  SKILL.md:   $INSTALL_DIR/skills/SKILL.md"
echo ""
