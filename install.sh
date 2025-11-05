#!/bin/bash
# Devibe One-Command Installer
# This installs Devibe to your Applications folder and sets it up to run

set -e

echo "╔════════════════════════════════════════╗"
echo "║      🌐 Devibe Installer 🌐            ║"
echo "║  Dev Server Monitor for macOS          ║"
echo "╚════════════════════════════════════════╝"
echo ""

# Check if Python 3 is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is not installed."
    echo "   Install it from: https://www.python.org/downloads/"
    exit 1
fi

echo "✅ Python 3 found: $(python3 --version)"
echo ""

# Create virtual environment
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi

# Activate and install dependencies
echo ""
echo "📥 Installing dependencies..."
source venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt
echo "✅ Dependencies installed"

# Install as LaunchAgent
echo ""
echo "🚀 Installing Devibe as a background service..."
./install_launch_agent.sh

echo ""
echo "Thank you for using Devibe! 🎉"
echo ""
echo "Look at your menu bar - Devibe should be running now!"
