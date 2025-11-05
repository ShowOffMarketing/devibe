#!/bin/bash
# Install Devibe as a LaunchAgent (proper macOS background service)

set -e

DEVIBE_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_NAME="com.somcrm.devibe.plist"
PLIST_PATH="$HOME/Library/LaunchAgents/$PLIST_NAME"

echo "╔════════════════════════════════════════╗"
echo "║   Installing Devibe LaunchAgent        ║"
echo "╚════════════════════════════════════════╝"
echo ""

# Make sure venv exists
if [ ! -d "$DEVIBE_DIR/venv" ]; then
    echo "❌ Virtual environment not found. Run ./install.sh first."
    exit 1
fi

# Create LaunchAgents directory if it doesn't exist
mkdir -p "$HOME/Library/LaunchAgents"

# Create the plist file
cat > "$PLIST_PATH" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.somcrm.devibe</string>

    <key>ProgramArguments</key>
    <array>
        <string>$DEVIBE_DIR/venv/bin/python</string>
        <string>$DEVIBE_DIR/devibe.py</string>
    </array>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <true/>

    <key>WorkingDirectory</key>
    <string>$DEVIBE_DIR</string>

    <key>StandardOutPath</key>
    <string>$HOME/Library/Logs/devibe.log</string>

    <key>StandardErrorPath</key>
    <string>$HOME/Library/Logs/devibe-error.log</string>
</dict>
</plist>
EOF

echo "✅ Created LaunchAgent plist"
echo ""

# Unload if already running
launchctl unload "$PLIST_PATH" 2>/dev/null || true

# Load the LaunchAgent
launchctl load "$PLIST_PATH"

echo "✅ Devibe is now running!"
echo ""
echo "╔════════════════════════════════════════╗"
echo "║        Installation Complete!          ║"
echo "╚════════════════════════════════════════╝"
echo ""
echo "🎉 Devibe is running in your menu bar"
echo ""
echo "📋 Useful commands:"
echo ""
echo "  Stop Devibe:"
echo "    launchctl unload ~/Library/LaunchAgents/$PLIST_NAME"
echo ""
echo "  Start Devibe:"
echo "    launchctl load ~/Library/LaunchAgents/$PLIST_NAME"
echo ""
echo "  Restart Devibe:"
echo "    launchctl unload ~/Library/LaunchAgents/$PLIST_NAME && launchctl load ~/Library/LaunchAgents/$PLIST_NAME"
echo ""
echo "  View logs:"
echo "    tail -f ~/Library/Logs/devibe.log"
echo ""
echo "  Uninstall:"
echo "    launchctl unload ~/Library/LaunchAgents/$PLIST_NAME"
echo "    rm ~/Library/LaunchAgents/$PLIST_NAME"
echo ""
echo "💡 Devibe will auto-start on login!"
echo ""
