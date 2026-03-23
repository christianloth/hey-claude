#!/usr/bin/env bash
set -euo pipefail

USERNAME=$(whoami)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "-> Installing Hey Claude for user: $USERNAME"

# 1. Install uv if missing
if ! command -v uv &> /dev/null; then
    echo "-> Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$PATH"
fi

# 2. Install system dependencies via Homebrew
if ! command -v ngrok &> /dev/null; then
    echo "-> Installing ngrok via Homebrew..."
    brew install ngrok/ngrok/ngrok
fi

if ! brew list portaudio &> /dev/null; then
    echo "-> Installing portaudio (required for PyAudio)..."
    brew install portaudio
fi

if ! brew list espeak-ng &> /dev/null; then
    echo "-> Installing espeak-ng (required for Kokoro TTS)..."
    brew install espeak-ng
fi

# 3. Create directories
mkdir -p "$PROJECT_DIR"/{logs,models,workspace,config}

# 4. Sync Python dependencies via uv
cd "$PROJECT_DIR"
uv sync

# 5. Prompt for ngrok static domain and substitute into plist
echo ""
echo "-> ngrok setup"
echo "  1. Go to https://dashboard.ngrok.com/domains"
echo "  2. Claim your free static domain (e.g. abc123.ngrok-free.app)"
echo "  3. Make sure you have run: ngrok config add-authtoken YOUR_TOKEN"
read -p "  Enter your static ngrok domain (e.g. abc123.ngrok-free.app): " NGROK_DOMAIN

# 6. Substitute real values into plist files
ESCAPED_PROJECT_DIR=$(echo "$PROJECT_DIR" | sed 's/[\/&]/\\&/g')
sed -i '' "s|PROJECTDIR_PLACEHOLDER|$PROJECT_DIR|g" launchagents/com.heyclaude.agent.plist
sed -i '' "s/PROJECTDIR_PLACEHOLDER/$ESCAPED_PROJECT_DIR/g" launchagents/com.heyclaude.ngrok.plist
sed -i '' "s/YOUR_STATIC_DOMAIN.ngrok-free.app/$NGROK_DOMAIN/g" launchagents/com.heyclaude.ngrok.plist

# Update .env with domain
if grep -q "NGROK_STATIC_DOMAIN=" .env; then
    sed -i '' "s|NGROK_STATIC_DOMAIN=.*|NGROK_STATIC_DOMAIN=$NGROK_DOMAIN|" .env
else
    echo "NGROK_STATIC_DOMAIN=$NGROK_DOMAIN" >> .env
fi

# 7. Copy plists to LaunchAgents
cp launchagents/com.heyclaude.agent.plist ~/Library/LaunchAgents/
cp launchagents/com.heyclaude.caffeinate.plist ~/Library/LaunchAgents/
cp launchagents/com.heyclaude.ngrok.plist ~/Library/LaunchAgents/

# 8. Load all three services
launchctl load ~/Library/LaunchAgents/com.heyclaude.agent.plist
launchctl load ~/Library/LaunchAgents/com.heyclaude.caffeinate.plist
launchctl load ~/Library/LaunchAgents/com.heyclaude.ngrok.plist

echo ""
echo "Installation complete!"
echo ""
echo "  Next steps:"
echo "  1. Download your Porcupine model into models/hey-claude.ppn"
echo "     (see models/DOWNLOAD_MODEL_HERE.txt)"
echo "  2. Fill in ANTHROPIC_API_KEY and PICOVOICE_ACCESS_KEY in .env"
echo "  3. System Settings > Privacy & Security > Microphone -- enable hey-claude"
echo "  4. System Settings > Battery > enable Optimized Battery Charging"
echo "  5. Your ngrok URL: https://$NGROK_DOMAIN"
echo "  6. Restart agent: launchctl kickstart -k gui/\$(id -u)/com.heyclaude.agent"
