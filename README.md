# Hey Claude

Always-on macOS voice agent powered by Claude Code. Listens for a wake word, transcribes speech locally with Whisper, executes tasks via the Claude Code CLI (with full access to MCP servers, skills, and plugins), and speaks responses aloud. Also exposes an HTTP API tunnelled through ngrok for iPhone Shortcut integration.

## Prerequisites

- macOS on Apple Silicon (or Intel)
- Python 3.11+
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed and authenticated
- USB microphone (recommended for clamshell/lid-closed operation)
- [uv](https://docs.astral.sh/uv/) package manager
- [ngrok](https://dashboard.ngrok.com/) account (for remote/iPhone access)

## Quick Start

```bash
# 1. Clone / enter the project
cd ~/hey-claude

# 2. Set up ngrok (one-time)
bash scripts/ngrok_setup.sh

# 3. Fill in your API keys
cp .env.example .env
# Edit .env with your real keys

# 4. Run the installer
bash scripts/install.sh
```

## Architecture

```
USB Mic --> openWakeWord --> Whisper STT --> claude -p --> Speaker (TTS)
                                                |
iPhone Shortcut --> ngrok --> FastAPI /prompt --> async job queue --> claude -p
                                                        |
                                                   Push notification
```

The runner shells out to `claude -p` (Claude Code CLI in non-interactive mode). This means every voice command has access to the same MCP servers, skills, plugins, and permissions as your interactive Claude Code sessions. Add a new MCP server in Claude Code and the voice agent picks it up automatically.

## Configuration

All settings are in `config/settings.yaml`. Secrets live in `.env` (never committed).

| Setting | Default | Description |
|---------|---------|-------------|
| `wake_word_model` | `hey_jarvis` | Pre-trained model name or path to custom `.onnx` |
| `whisper_model` | `base.en` | Whisper model size (`tiny.en` / `base.en` / `small.en`) |
| `tts_engine` | `say` | `say` (macOS built-in) or `kokoro` |
| `api_port` | `8080` | Local API port |
| `max_turns` | `15` | Max Claude conversation turns per request |
| `permission_mode` | `bypassPermissions` | Claude Code permission mode |

## API Endpoints

All endpoints except `/health` require `Authorization: Bearer <token>`.

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/prompt` | Submit a prompt. Returns `job_id` immediately. |
| `GET` | `/job/{job_id}` | Check job status and result. |
| `GET` | `/health` | Health check (no auth). |
| `POST` | `/voice` | Submit raw WAV audio for STT + execution. |

### Finding your API token

After first launch, check `logs/agent.log` for:
```
Generated API token: abc123xyz...  (saved to .env)
```

## iPhone Shortcut Setup

### Voice Shortcut ("Hey Siri, Hey Claude")

1. **Dictate Text** -- leave prompt blank, uses Siri dictation. Save as `UserPrompt`.
2. **Get Contents of URL** -- `https://YOURSUBDOMAIN.ngrok-free.app/prompt`
3. Method: `POST`
4. Headers: `Authorization: Bearer YOUR_TOKEN`, `Content-Type: application/json`
5. Body (JSON): `{"prompt": "[UserPrompt]", "notify": true}`
6. **Show Result** -- confirms the task was received with `job_id`

### Text Shortcut (type from anywhere)

1. **Ask for Input** -- "What should Claude do?" Save as `UserPrompt`.
2. Same steps 2-6 as above.

### Verifying the tunnel

```bash
curl https://YOURSUBDOMAIN.ngrok-free.app/health
# Expected: {"status": "ok", ...}

# ngrok local dashboard
open http://localhost:4040
```

## LaunchAgents

Three LaunchAgents keep everything running:

- `com.heyclaude.agent` -- the main daemon (via `scripts/start-daemon.sh` which sources your shell environment)
- `com.heyclaude.caffeinate` -- prevents system sleep (`caffeinate -i`)
- `com.heyclaude.ngrok` -- persistent ngrok tunnel

### Managing services

```bash
# Restart the agent
launchctl kickstart -k gui/$(id -u)/com.heyclaude.agent

# Check status
launchctl list | grep heyclaude

# View logs
tail -f logs/agent.log
```

## Custom Wake Word

The default wake word is "Hey Jarvis" (pre-trained). To use a custom wake word like "Hey Claude":

1. Train a model using [openWakeWord](https://github.com/dscripka/openWakeWord#training-new-models)
2. Place the `.onnx` file in `models/`
3. Update `config/settings.yaml`:
   ```yaml
   wake_word_model: models/hey_claude.onnx
   ```
4. Restart the daemon

## Power and Battery

- `caffeinate -i` prevents system sleep while allowing display sleep
- Keep MacBook plugged in when running as always-on agent
- Enable Optimized Battery Charging in System Settings > Battery
- USB mic stays powered regardless of lid state

## Development

```bash
# Install dev dependencies
uv sync --dev

# Run tests
uv run pytest

# Lint
uv run ruff check agent/

# Test microphone
uv run python scripts/test_mic.py
```
