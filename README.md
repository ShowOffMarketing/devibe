# Devibe 🌐

**A macOS menu bar app to monitor and kill zombie development servers.**

Never again wonder why your CPU is at 120% because you forgot to close that Next.js server from three days ago!

![Devibe in action](https://img.shields.io/badge/macOS-Menu%20Bar%20App-blue?logo=apple)

## What Does It Do?

- **Shows active server count** in your menu bar
- **Auto-detects** Node.js, Next.js, React, Flask, Django, Rails, and more
- **One-click kill** for individual servers or all at once
- **Runs silently** in the background - no terminal windows
- **Auto-refreshes** every 5 seconds

## Installation

### Quick Install (One Command)

```bash
git clone git@github.com:ShowOffMarketing/devibe.git
cd devibe
./install.sh
```

That's it! The installer will:
1. Set up the Python environment
2. Install dependencies
3. Install Devibe as a background service (LaunchAgent)
4. Start Devibe automatically

**Devibe will appear in your menu bar immediately and auto-start on login!**

### Manual Install

If you prefer to do it step by step:

```bash
# 1. Clone the repo
git clone git@github.com:ShowOffMarketing/devibe.git
cd devibe

# 2. Set up Python environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Install as LaunchAgent
./install_launch_agent.sh
```

That's it! Devibe will start immediately and run on every login.

## Features

### Auto-Detection

Devibe automatically detects servers from:

- **Node.js**: Express, Fastify, etc.
- **Frontend**: Next.js, React (CRA, Vite), Angular
- **Python**: Flask, Django, Uvicorn, Gunicorn
- **Ruby**: Rails, Puma
- **PHP** servers
- **Go** servers
- Any process listening on ports 3000+ or common dev ports

### Menu Bar Interface

Click the menu bar icon to:
- View all active servers with port numbers
- Kill individual servers
- Kill all servers at once (⚠️ be careful!)
- Manually refresh the list

### Silent Operation

- Runs in the background (no Dock icon)
- No terminal windows
- Minimal CPU/memory usage
- Only appears in your menu bar

## Usage

### Using Devibe

After installation, Devibe runs automatically:
- Look for the **server icon** in your menu bar (top-right)
- You'll see a **number** showing active servers (or blank if none)
- Click the icon to interact with it

### Killing Servers

- Click the icon to see all servers
- Click "Kill server on port XXXX" for specific servers
- Use "⚠️ Kill All Servers" to stop everything

### Managing Devibe

**Devibe automatically starts on login!** No configuration needed.

To control Devibe manually:

```bash
# Stop Devibe
launchctl unload ~/Library/LaunchAgents/com.somcrm.devibe.plist

# Start Devibe
launchctl load ~/Library/LaunchAgents/com.somcrm.devibe.plist

# Restart Devibe
launchctl unload ~/Library/LaunchAgents/com.somcrm.devibe.plist && \
launchctl load ~/Library/LaunchAgents/com.somcrm.devibe.plist

# View logs
tail -f ~/Library/Logs/devibe.log
```

## FAQ

### Why isn't my server showing up?

Devibe looks for:
1. Processes matching common dev server patterns (node, python, etc.)
2. Processes listening on ports 3000+ or common dev ports

Custom servers might not be detected if they don't match these patterns.

### Does closing my laptop kill servers?

**No!** Sleep mode keeps servers running. You need to either:
- Use Devibe to kill them
- Manually Ctrl+C in each terminal
- Shut down or restart your computer

### Does Ctrl+C close all servers?

**No.** Ctrl+C only closes the server in that specific terminal tab. This is exactly why Devibe exists!

### Can I customize the icon?

Yes! See [Customizing Icons](#customizing-icons) below.

## Customizing Icons

The app uses macOS system icons by default. To customize:

1. Replace `icons/menubar-icon.png` (16x16px) and `icons/menubar-icon@2x.png` (32x32px)
2. Replace `icons/app-icon.png` (1024x1024px)
3. Run: `./create-app-icon.sh icons/app-icon.png`
4. Rebuild: `./build_shareable_app.sh`

See `icons/README.md` for detailed icon guidelines.

## Uninstall

```bash
# Stop and remove LaunchAgent
launchctl unload ~/Library/LaunchAgents/com.somcrm.devibe.plist
rm ~/Library/LaunchAgents/com.somcrm.devibe.plist

# Remove logs (optional)
rm ~/Library/Logs/devibe*.log

# Remove the cloned repo
cd .. && rm -rf devibe
```

## Requirements

- macOS 10.13 or later
- Python 3.7 or later
- About 50MB of disk space

## Troubleshooting

### Devibe isn't appearing in menu bar

Check if it's running:
```bash
pgrep -lf devibe.py
```

If not running, check the logs:
```bash
tail ~/Library/Logs/devibe-error.log
```

Restart Devibe:
```bash
launchctl unload ~/Library/LaunchAgents/com.somcrm.devibe.plist
launchctl load ~/Library/LaunchAgents/com.somcrm.devibe.plist
```

### "Permission denied" when killing servers

Some system processes may require elevated permissions. This is rare for dev servers.

### Dependencies won't install

Make sure you have Python 3.7+:
```bash
python3 --version
```

If not, install from [python.org](https://www.python.org/downloads/)

## Contributing

Found a bug? Have an idea for a feature?

1. Open an issue describing the problem/feature
2. Fork the repo
3. Create a feature branch
4. Submit a pull request

## License

MIT License - feel free to use and modify as needed.

## Credits

Built with:
- [rumps](https://github.com/jaredks/rumps) - Ridiculously Uncomplicated macOS Python Statusbar apps
- [psutil](https://github.com/giampaolo/psutil) - Cross-platform process utilities

---

**Made with ☕ by developers who forgot to close their servers one too many times.**

Star ⭐ this repo if Devibe saved your CPU!
