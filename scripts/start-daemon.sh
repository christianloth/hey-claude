#!/bin/zsh
# Load the user's full interactive shell environment so that CLI tools
# (claude, gh, npm, etc.) are on PATH when the daemon runs.

# Source zsh profiles to pick up PATH, nvm, cargo, etc.
[[ -f "$HOME/.zprofile" ]] && source "$HOME/.zprofile"
[[ -f "$HOME/.zshrc" ]]    && source "$HOME/.zshrc"

PROJECT_DIR="${0:A:h:h}"
cd "$PROJECT_DIR"

exec "$PROJECT_DIR/.venv/bin/python" -m agent.main
