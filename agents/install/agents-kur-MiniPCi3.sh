#!/usr/bin/env bash
# Üretilmiş kurulum betiği — MiniPCi3 / developer
set -euo pipefail
REPO="${AGENTS_REPO:-$(pwd)}"
[ -x "$REPO/agents/bin/agents" ] || { echo "✗ repo bulunamadı: $REPO (AGENTS_REPO ile ver)" >&2; exit 2; }
CFG="${XDG_CONFIG_HOME:-$HOME/.config}/agents/gelistirici.toml"
TOKEN="${XDG_CONFIG_HOME:-$HOME/.config}/gelistirici/gelistirici.token"
DSH_EV="${DSH_HOME:-$HOME/.dsh}"
OVERLAY="$DSH_EV/agents-overlay-lite.yml"
mkdir -p "$(dirname "$CFG")" "$DSH_EV"
chmod 700 "$(dirname "$TOKEN")" 2>/dev/null || true
if [ ! -f "$TOKEN" ]; then
  echo "✗ token yok: $TOKEN" >&2
  echo "  Bu dosyayı 0600 izniyle koyun (Token: GitHub > Settings > Developer settings)." >&2
  exit 3
fi
chmod 600 "$TOKEN"
if [ ! -f "$OVERLAY" ]; then
  cp "$REPO/agents/install/dsh-overlay-lite.example.yml" "$OVERLAY"
fi
{
  echo "instance = \"gelistirici\""
  echo "repo = \"hakkisabah/yourkiosk\""
  echo "base_branch = \"main\""
  echo "gorev_etiketi = \"agents/gorev\""
  if [ "developer" != "decision" ]; then
    echo "dsh_profile = \"headless\""
    echo "dsh_checkout = \"${DSH_CHECKOUT:-$HOME/deepseek-harness}\""
    echo "dsh_home = \"$DSH_EV\""
    echo "dsh_patch = \"$OVERLAY\""
  fi
  echo "state_dir = \"${XDG_STATE_HOME:-$HOME/.local/state}/agents/gelistirici\""
  echo "workdir = \"${XDG_STATE_HOME:-$HOME/.local/state}/agents/gelistirici/work\""
  echo "skills_root = \"${XDG_DATA_HOME:-$HOME/.local/share}/agents/gelistirici/skills\""
  echo ""
  echo "[[agents]]"
  echo "name = \"MiniPCi3\""
  echo "role = \"developer\""
  echo "machine = \"MiniPCi3\""
  echo "token_file = \"$TOKEN\""
} > "$CFG"
chmod 600 "$CFG"
cd "$REPO"
./agents/bin/agents --config "$CFG" doctor
./agents/bin/agents --config "$CFG" install --enable
systemctl --user list-units 'agents@*' --no-pager
echo "✓ MiniPCi3 / developer kuruldu: $CFG"
