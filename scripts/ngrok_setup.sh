#!/usr/bin/env bash
# Run this ONCE before install.sh

# 1. Install ngrok
brew install ngrok/ngrok/ngrok

# 2. Authenticate (get token from https://dashboard.ngrok.com/authtokens)
read -p "Enter your ngrok authtoken: " NGROK_TOKEN
ngrok config add-authtoken "$NGROK_TOKEN"

echo ""
echo "Now claim your free static domain at: https://dashboard.ngrok.com/domains"
echo "It looks like: abc123.ngrok-free.app (one free domain per account)"
echo "Then run: bash scripts/install.sh"
