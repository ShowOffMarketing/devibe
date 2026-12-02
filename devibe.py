#!/usr/bin/env python3
"""
Devibe - Development Server Monitor
A macOS menu bar app to monitor and manage active development servers
"""

import rumps
import psutil
import signal
import os
import sys
import time
import subprocess
from typing import List, Dict, Optional
from datetime import datetime

# Hide from Dock - menu bar only
import AppKit
info = AppKit.NSBundle.mainBundle().infoDictionary()
info["LSUIElement"] = "1"


# Server type constants
SERVER_TYPE_CLAUDE = 'claude'
SERVER_TYPE_PREVIEW = 'preview'
SERVER_TYPE_API = 'api'
SERVER_TYPE_VSCODE = 'vscode'
SERVER_TYPE_OTHER = 'other'
SERVER_TYPE_STREAMDECK = 'streamdeck'

# Background helpers that live and die with another app (not dev servers you started).
HELPER_TYPES = {SERVER_TYPE_VSCODE, SERVER_TYPE_STREAMDECK}

SERVER_TYPE_ICONS = {
    SERVER_TYPE_CLAUDE: '🤖',
    SERVER_TYPE_PREVIEW: '🌐',
    SERVER_TYPE_API: '⚡',
    SERVER_TYPE_VSCODE: '🖥️',
    SERVER_TYPE_OTHER: '📦',
    SERVER_TYPE_STREAMDECK: '🎛️',
}

SERVER_TYPE_LABELS = {
    SERVER_TYPE_CLAUDE: 'Claude Code',
    SERVER_TYPE_PREVIEW: 'Live Preview',
    SERVER_TYPE_API: 'API Server',
    SERVER_TYPE_VSCODE: 'VS Code',
    SERVER_TYPE_OTHER: 'Dev Server',
    SERVER_TYPE_STREAMDECK: 'Stream Deck',
}

# ---------- Icons (Isaac 12/2: "Icons, not emojis") ----------
# Apple SF Symbols + one drawn robot (macOS has no robot symbol; Isaac picked the drawn one).
from AppKit import (NSImage, NSImageSymbolConfiguration, NSColor, NSBezierPath, NSTextAttachment,
                    NSMutableAttributedString, NSAttributedString, NSFont,
                    NSFontAttributeName, NSForegroundColorAttributeName)

SERVER_TYPE_SYMBOLS = {
    SERVER_TYPE_CLAUDE: 'bubble.left',
    SERVER_TYPE_PREVIEW: 'globe',
    SERVER_TYPE_API: 'bolt',
    SERVER_TYPE_VSCODE: 'chevron.left.forwardslash.chevron.right',
    SERVER_TYPE_OTHER: 'server.rack',
    SERVER_TYPE_STREAMDECK: 'slider.horizontal.3',
}
STATUS_DOTS = {  # chat status -> (dot color, words)
    'busy': ('systemGreenColor', 'working'),
    'idle': ('systemGrayColor', 'idle'),
    'waiting': ('systemYellowColor', 'waiting on you'),
    'needs_input': ('systemYellowColor', 'waiting on you'),
}


def symbol_image(name: str, size: float = 13, color=None):
    """An SF Symbol. No color = template (macOS tints it for light/dark); a color = drawn in it."""
    img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
    if img is None:
        return None
    cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_(size, 0.0)
    if color is not None:
        cfg = cfg.configurationByApplyingConfiguration_(
            NSImageSymbolConfiguration.configurationWithPaletteColors_([color]))
    img = img.imageWithSymbolConfiguration_(cfg)
    img.setTemplate_(color is None)
    return img


def robot_image(size: float = 15, color=None):
    """The drawn robot: rounded head, two eyes, antenna (option #17)."""
    def draw(rect):
        (color or NSColor.blackColor()).set()
        w = rect.size.width
        head = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(((w * .12, w * .10), (w * .76, w * .58)), w * .17, w * .17)
        head.setLineWidth_(max(1.2, w * .085))
        head.stroke()
        NSBezierPath.fillRect_(((w * .465, w * .68), (w * .07, w * .14)))
        NSBezierPath.bezierPathWithOvalInRect_(((w * .405, w * .80), (w * .19, w * .17))).fill()
        for ex in (.31, .58):
            NSBezierPath.bezierPathWithOvalInRect_(((w * ex, w * .31), (w * .115, w * .14))).fill()
        return True
    img = NSImage.imageWithSize_flipped_drawingHandler_((size, size), False, draw)
    img.setTemplate_(color is None)
    return img


def set_item_image(item, img):
    """Put an icon on a rumps MenuItem."""
    try:
        if img is not None:
            item._menuitem.setImage_(img)
    except Exception:
        pass


def attach(img, dy: float = -3):
    att = NSTextAttachment.alloc().init()
    att.setImage_(img)
    sz = img.size()
    att.setBounds_(((0, dy), (sz.width, sz.height)))
    return NSAttributedString.attributedStringWithAttachment_(att)


# Helpers Isaac chose to hide (by plain-English name). Hidden items still run; Devibe just
# doesn't list or count them. Persisted so they stay hidden across restarts.
HIDDEN_FILE = os.path.expanduser('~/Library/Application Support/Devibe/hidden.json')

# Claude Code chats: Claude Code writes ~/.claude/sessions/<pid>.json for every running chat.
CLAUDE_SESSIONS_DIR = os.path.expanduser('~/.claude/sessions')
CHAT_STATUS_LABELS = {
    'busy': '🟢 working',
    'idle': '⚪️ idle',
    'waiting': '🟡 waiting on you',
    'needs_input': '🟡 waiting on you',
}
# Friendly names for the tools (MCP servers etc.) a chat runs. Matched against the command
# line, which is NEVER shown (it can contain access tokens).
TOOL_NAMES = [
    ('jcodemunch', 'jCodeMunch (code search)'),
    ('mcp-server-supabase', 'Supabase'),
    ('supabase', 'Supabase'),
    ('chrome-devtools', 'Chrome DevTools'),
    ('mcp-server-typescript', 'DataForSEO'),
    ('dataforseo', 'DataForSEO'),
    ('remotion', 'Remotion docs'),
    ('ref-tools', 'Ref docs'),
    ('bin/rea mcp', 'REA (reverse engineering)'),
    ('sourcekit-lsp', 'Swift language helper'),
    ('typescript-language-server', 'TypeScript language helper'),
    ('pyright', 'Python language helper'),
    ('playwright', 'Playwright'),
    ('apify', 'Apify'),
    ('meta-ads', 'Meta Ads'),
    ('requesty', 'Requesty docs'),
    ('caffeinate', 'Keep-awake (Mac stays awake while it works)'),
]

# Framework detection patterns
FRAMEWORK_PATTERNS = {
    'next': 'Next.js',
    'vite': 'Vite',
    'react-scripts': 'React',
    'webpack-dev': 'Webpack',
    'parcel': 'Parcel',
    'flask': 'Flask',
    'django': 'Django',
    'uvicorn': 'FastAPI',
    'gunicorn': 'Gunicorn',
    'rails': 'Rails',
    'puma': 'Puma',
    'hugo': 'Hugo',
    'express': 'Express',
}

# Folders that are NOT project names - we should go up one level
BUILD_FOLDERS = {
    'dist', 'build', 'out', 'output', '.next', '.nuxt', '.output',
    'node_modules', '.cache', 'coverage', 'public', 'static',
    'src', 'lib', 'app', 'pages', 'components', 'server', 'client',
    '.git', '.svn', 'tmp', 'temp', 'logs', 'log',
    'frontend', 'backend', 'api', 'web', 'www'  # Common project subdirectories
}

# Project marker files - if a folder has these, it's likely a project root
PROJECT_MARKERS = ['package.json', '.git', 'Cargo.toml', 'setup.py', 'go.mod', 'Gemfile', 'pom.xml', 'build.gradle']


class ServerInfo:
    """Represents information about a detected server process"""

    def __init__(
        self,
        pid: int,
        port: int,
        name: str,
        cmdline: str,
        cpu_percent: float = 0.0,
        memory_mb: float = 0.0,
        cpu_time_mins: float = 0.0,
        start_time: Optional[float] = None,
        parent_pid: Optional[int] = None,
        framework: Optional[str] = None,
        project_name: Optional[str] = None,
        server_type: str = SERVER_TYPE_OTHER,
        child_count: int = 0,
        vscode_extension: Optional[str] = None,
        friendly_name: Optional[str] = None,
    ):
        self.pid = pid
        self.port = port
        self.name = name
        self.cmdline = cmdline
        self.cpu_percent = cpu_percent
        self.memory_mb = memory_mb
        self.cpu_time_mins = cpu_time_mins
        self.start_time = start_time
        self.parent_pid = parent_pid  # None if this is a root/parent process
        self.framework = framework
        self.project_name = project_name
        self.server_type = server_type
        self.child_count = child_count  # Number of child processes (for parents)
        self.vscode_extension = vscode_extension  # VS Code extension name (e.g., "Pylance")
        self.friendly_name = friendly_name  # Plain-English name, e.g. "Stream Deck plugin: Twitch"

    @property
    def is_helper(self) -> bool:
        """Part of another app (Stream Deck plugin, VS Code helper), not a dev server you started"""
        return self.server_type in HELPER_TYPES

    @property
    def is_stale(self) -> bool:
        """Check if this server might be a zombie/stale process"""
        # Stale if: >24hrs old OR >120min CPU time OR >2GB memory
        # Thresholds set higher to avoid false positives with modern dev servers.
        # Helpers live as long as their app (VS Code open for days is normal), so age doesn't count for them.
        if self.start_time and self.server_type not in HELPER_TYPES:
            age_hours = (time.time() - self.start_time) / 3600
            if age_hours > 24:
                return True
        if self.cpu_time_mins > 120:
            return True
        if self.memory_mb > 2048:  # 2GB
            return True
        return False

    @property
    def age_display(self) -> Optional[str]:
        """Get human-readable age for display"""
        if not self.start_time:
            return None
        age_secs = time.time() - self.start_time
        if age_secs < 3600:
            return None  # Less than 1 hour, don't show
        elif age_secs < 86400:
            hours = int(age_secs / 3600)
            return f"{hours}h+"
        else:
            days = int(age_secs / 86400)
            return f"{days}d+"

    @property
    def type_icon(self) -> str:
        """Get the icon for this server type"""
        return SERVER_TYPE_ICONS.get(self.server_type, '📦')

    @property
    def type_label(self) -> str:
        """Get the label for this server type"""
        return SERVER_TYPE_LABELS.get(self.server_type, 'Dev Server')

    def __repr__(self):
        return f"ServerInfo(pid={self.pid}, port={self.port}, name={self.name}, type={self.server_type})"


class DevibeApp(rumps.App):
    """Main menu bar application"""

    def __init__(self):
        super(DevibeApp, self).__init__("Devibe", "Devibe")
        self.servers: List[ServerInfo] = []
        self.chats: List[dict] = []
        self.hidden = self._load_hidden()
        self.hidden_servers: List[ServerInfo] = []
        self.chat_servers: Dict[int, ServerInfo] = {}
        self.process_cpu_cache: Dict[int, psutil.Process] = {}  # Cache Process objects for CPU tracking

        # Try to use custom icon if available
        self.use_custom_icon = self._setup_custom_icon()

        # Common dev server indicators
        self.dev_patterns = [
            'node', 'npm', 'next', 'react-scripts', 'vite',
            'webpack', 'parcel', 'gulp', 'grunt',
            'python', 'flask', 'django', 'uvicorn', 'gunicorn',
            'ruby', 'rails', 'puma', 'thin',
            'php', 'apache', 'nginx',
            'go run', 'hugo',
        ]

        # Common dev ports
        self.common_ports = [
            3000, 3001, 3002, 3003,  # React, Next.js
            4200, 4201,               # Angular
            5000, 5001,               # Flask
            5173, 5174,               # Vite
            8000, 8001, 8080, 8081,   # Django, general dev
            8888,                     # Jupyter
            9000, 9001,               # Various
        ]

        # Set up timer to refresh every 5 seconds
        self.timer = rumps.Timer(self.refresh_servers, 5)
        self.timer.start()

        # Initial refresh
        self.refresh_servers(None)

    # ---------- Hidden helpers ----------

    def _load_hidden(self) -> set:
        import json
        try:
            with open(HIDDEN_FILE, encoding='utf-8') as f:
                return set(json.load(f))
        except Exception:
            return set()

    def _save_hidden(self):
        import json
        try:
            os.makedirs(os.path.dirname(HIDDEN_FILE), exist_ok=True)
            with open(HIDDEN_FILE, 'w', encoding='utf-8') as f:
                json.dump(sorted(self.hidden), f, indent=2)
        except Exception:
            pass

    def hide(self, name: str):
        self.hidden.add(name)
        self._save_hidden()
        self.refresh_servers(None)

    def unhide(self, name: str):
        self.hidden.discard(name)
        self._save_hidden()
        self.refresh_servers(None)

    # ---------- Claude Code chats ----------

    def _tool_name(self, cmdline_str: str) -> str:
        low = cmdline_str.lower()
        first = os.path.basename(cmdline_str.split(' ')[0]) if cmdline_str else ''
        if first in ('zsh', 'sh', 'bash', '-zsh', '-bash', 'fish'):
            return 'Running a command right now'
        for key, label in TOOL_NAMES:
            if key in low:
                return label
        import re
        m = re.search(r'npm exec (@?[\w./-]+)', cmdline_str) or re.search(r'uvx (?:--from \S+ )?([\w.-]+)', cmdline_str)
        if m:
            return m.group(1).split('/')[-1].split('@')[0] or 'Tool'
        return os.path.basename(cmdline_str.split(' ')[0]) or 'Tool'

    def _host_app(self, proc: psutil.Process) -> str:
        """Which app the chat runs in, from its parent processes."""
        try:
            for parent in proc.parents()[:10]:
                n = parent.name()
                if n.startswith('Code Helper') or n in ('Code', 'Electron') and 'Visual Studio Code' in (parent.exe() or ''):
                    return 'VS Code'
                if n == 'Cursor' or n.startswith('Cursor Helper'):
                    return 'Cursor'
                if n == 'Terminal':
                    return 'Terminal'
                if n in ('iTerm2', 'iTermServer'):
                    return 'iTerm'
                if n in ('ghostty', 'Ghostty', 'Warp', 'stable'):
                    return n.capitalize()
                if n == 'Claude':
                    return 'Claude app'
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
        return 'terminal'

    def _git_branch(self, cwd: str) -> Optional[str]:
        try:
            r = subprocess.run(['git', '-C', cwd, 'rev-parse', '--abbrev-ref', 'HEAD'],
                               capture_output=True, text=True, timeout=1)
            b = r.stdout.strip()
            return b if r.returncode == 0 and b else None
        except Exception:
            return None

    def find_chats(self) -> List[dict]:
        """Every running Claude Code chat: name, folder, status, app, and what runs under it."""
        import json
        chats = []
        try:
            files = [f for f in os.listdir(CLAUDE_SESSIONS_DIR) if f.endswith('.json')]
        except Exception:
            return chats
        for f in files:
            try:
                with open(os.path.join(CLAUDE_SESSIONS_DIR, f), encoding='utf-8') as fh:
                    info = json.load(fh)
                pid = int(info.get('pid'))
                if not psutil.pid_exists(pid):
                    continue
                proc = psutil.Process(pid)
                started = (info.get('startedAt') or 0) / 1000
                if started and abs(proc.create_time() - started) > 600:
                    continue  # stale file, pid reused by something else
                cwd = info.get('cwd') or ''
                tools, tool_pids, servers = [], set(), []
                for child in proc.children():
                    try:
                        sub = [child] + child.children(recursive=True)
                        mem = sum(p.memory_info().rss for p in sub) / (1024 * 1024)
                        tools.append((self._tool_name(' '.join(child.cmdline())), mem))
                        tool_pids.update(p.pid for p in sub)
                    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                        continue
                for d in proc.children(recursive=True):
                    port = self._get_listening_port(d)
                    if port:
                        servers.append((d.pid, port))
                mem = proc.memory_info().rss / (1024 * 1024)
                chats.append({
                    'pid': pid,
                    'name': info.get('name') or info.get('sessionId', '')[:8],
                    'status': info.get('status') or '',
                    'cwd': cwd,
                    'project': os.path.basename(cwd.rstrip('/')) or cwd,
                    'branch': self._git_branch(cwd) if cwd else None,
                    'host': self._host_app(proc),
                    'started': proc.create_time(),
                    'memory_mb': mem,
                    'tools': self._merge_tools(tools),
                    'descendants': tool_pids | {d.pid for d in proc.children(recursive=True)},
                    'servers': servers,
                    'agents': self._agents(info.get('sessionId', '')) if info.get('sessionId') else [],
                })
            except Exception:
                continue
        chats.sort(key=lambda c: c['started'])
        return chats

    def _chat_title(self, item, name, where, dot_color, status, n_agents):
        """Chat row with a real colored status dot (not an emoji)."""
        try:
            attrs = {NSFontAttributeName: NSFont.menuFontOfSize_(0)}
            t = NSMutableAttributedString.alloc().initWithString_attributes_(f"{name} · {where} · ", attrs)
            dot = symbol_image('circle.fill', 8, getattr(NSColor, dot_color)())
            if dot is not None:
                t.appendAttributedString_(attach(dot, dy=0))
            t.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(f" {status}", attrs))
            if n_agents:
                t.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_("   ", attrs))
                t.appendAttributedString_(attach(robot_image(13, NSColor.labelColor()), dy=-2))
                t.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(f" {n_agents}", attrs))
            item._menuitem.setAttributedTitle_(t)
        except Exception:
            pass

    def _merge_tools(self, tools: list) -> list:
        """Same tool twice (e.g. two running commands) -> one line with a count."""
        merged: Dict[str, list] = {}
        for name, mem in tools:
            m = merged.setdefault(name, [0, 0.0])
            m[0] += 1
            m[1] += mem
        return sorted(((f"{n} ×{c}" if c > 1 else n), mem) for n, (c, mem) in merged.items())

    def _agents(self, session_id: str) -> List[dict]:
        """Agents a chat started. They run INSIDE the chat's process (no process of their own), so
        they're read from Claude Code's per-agent status files: .../<session>/subagents/agent-*.meta.json
        ({"description": ..., "agentType": ..., "finished": true/false})."""
        import glob, json
        out = []
        pattern = os.path.expanduser(f'~/.claude/projects/*/{session_id}/subagents/*.meta.json')
        for meta in glob.glob(pattern):
            try:
                with open(meta, encoding='utf-8') as f:
                    m = json.load(f)
                log = meta.replace('.meta.json', '.jsonl')
                last = os.path.getmtime(log) if os.path.exists(log) else os.path.getmtime(meta)
                started = os.path.getctime(meta)
                finished = m.get('finished')
                if finished is None:
                    finished = time.time() - last > 120  # older files: no flag, judge by activity
                out.append({
                    'description': m.get('description') or m.get('agentType') or 'Agent',
                    'type': m.get('agentType') or '',
                    'running': not finished,
                    'started': started,
                    'last': last,
                    'depth': m.get('spawnDepth') or 1,
                })
            except Exception:
                continue
        out.sort(key=lambda a: a['started'])
        return out

    def _age(self, start: float) -> str:
        secs = time.time() - start
        if secs < 3600:
            return f"{int(secs / 60)} min"
        if secs < 86400:
            return f"{int(secs / 3600)} h"
        return f"{int(secs / 86400)} d"

    def _setup_custom_icon(self) -> bool:
        """Check if custom icon exists and set it up"""
        try:
            # Get the directory where the script/app is located
            if getattr(sys, 'frozen', False):
                # Running as compiled app
                bundle_dir = os.environ.get('RESOURCEPATH', os.path.dirname(sys.executable))
                icon_path = os.path.join(bundle_dir, 'icons', 'menubar-icon.png')
            else:
                # Running as script
                script_dir = os.path.dirname(os.path.abspath(__file__))
                icon_path = os.path.join(script_dir, 'icons', 'menubar-icon.png')

            if os.path.exists(icon_path):
                # Set template to True so macOS handles dark mode automatically
                self.icon = icon_path
                self.template = True
                return True
            return False
        except Exception:
            return False

    def _detect_server_type(self, proc: psutil.Process, cmdline_str: str) -> str:
        """Detect if this is Claude Code, a preview server, API server, VS Code, or other"""
        cmdline_lower = cmdline_str.lower()

        # Stream Deck plugins (Node processes Elgato's app runs for each plugin)
        if 'com.elgato.streamdeck' in cmdline_lower or '.sdplugin' in cmdline_lower:
            return SERVER_TYPE_STREAMDECK
        try:
            cwd = self._get_cwd_via_lsof(proc.pid)
            if cwd and '.sdplugin' in cwd.lower():
                return SERVER_TYPE_STREAMDECK
        except Exception:
            pass

        # Check for VS Code internal processes FIRST (before other checks)
        # These are language servers, extensions, etc. that run inside VS Code
        if 'code helper' in cmdline_lower or 'visual studio code' in cmdline_lower:
            return SERVER_TYPE_VSCODE
        if '.vscode/extensions/' in cmdline_str or '.vscode\\extensions\\' in cmdline_str:
            return SERVER_TYPE_VSCODE

        # Also check the cwd - VS Code extensions run from extension directories
        try:
            cwd = self._get_cwd_via_lsof(proc.pid)
            if cwd and '.vscode/extensions/' in cwd:
                return SERVER_TYPE_VSCODE
        except Exception:
            pass

        # Check for Claude Code (MCP server, claude CLI, etc.)
        if any(x in cmdline_lower for x in ['claude', 'mcp', 'anthropic']):
            return SERVER_TYPE_CLAUDE

        # Check parent process - if spawned by VS Code extension with Claude
        try:
            parent = proc.parent()
            if parent:
                parent_cmdline = parent.cmdline()
                if parent_cmdline:
                    parent_cmd = ' '.join(parent_cmdline).lower()
                    if 'claude' in parent_cmd or 'mcp' in parent_cmd:
                        return SERVER_TYPE_CLAUDE
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

        # Live preview servers (frontend dev servers)
        if any(x in cmdline_lower for x in ['next', 'vite', 'webpack-dev', 'react-scripts', 'parcel', 'nuxt', 'gatsby']):
            return SERVER_TYPE_PREVIEW

        # API/backend servers
        if any(x in cmdline_lower for x in ['flask', 'django', 'uvicorn', 'fastapi', 'express', 'rails', 'gunicorn', 'puma']):
            return SERVER_TYPE_API

        return SERVER_TYPE_OTHER

    def _detect_framework(self, cmdline_str: str) -> Optional[str]:
        """Detect the framework/tool being used"""
        cmdline_lower = cmdline_str.lower()
        for pattern, name in FRAMEWORK_PATTERNS.items():
            if pattern in cmdline_lower:
                return name
        return None

    def _get_vscode_extension_name(self, proc: psutil.Process, cmdline_str: str) -> Optional[str]:
        """Extract VS Code extension friendly name from cmdline or cwd"""
        import re

        # Try to find the extension path in cmdline first
        search_str = cmdline_str

        # Also check cwd if not found in cmdline
        try:
            cwd = self._get_cwd_via_lsof(proc.pid)
            if cwd:
                search_str = search_str + ' ' + cwd
        except Exception:
            pass

        # Look for patterns like .vscode/extensions/ms-python.vscode-pylance-2025.10.2
        match = re.search(r'\.vscode[/\\]extensions[/\\]([^/\\:\s]+)', search_str)
        if match:
            ext_id = match.group(1)
            # Extract friendly name from extension ID
            ext_lower = ext_id.lower()

            # Common VS Code extensions with friendly names
            if 'pylance' in ext_lower:
                return 'Pylance'
            if 'typescript' in ext_lower:
                return 'TypeScript'
            if 'python' in ext_lower and 'pylance' not in ext_lower:
                return 'Python'
            if 'eslint' in ext_lower:
                return 'ESLint'
            if 'prettier' in ext_lower:
                return 'Prettier'
            if 'copilot' in ext_lower:
                return 'Copilot'
            if 'vetur' in ext_lower:
                return 'Vetur'
            if 'rust-analyzer' in ext_lower:
                return 'Rust Analyzer'
            if 'go' in ext_lower:
                return 'Go'

            # Fallback: extract the name part after the publisher
            # ms-python.vscode-pylance-2025.10.2 -> vscode-pylance -> Vscode Pylance
            parts = ext_id.split('.')
            if len(parts) >= 2:
                name_part = parts[1]
                # Remove version suffix (e.g., -2025.10.2)
                name_part = re.sub(r'-\d+\.\d+\.\d+.*$', '', name_part)
                # Remove 'vscode-' prefix
                name_part = name_part.replace('vscode-', '').replace('vscode_', '')
                return name_part.replace('-', ' ').replace('_', ' ').title()

        return 'Extension'

    def _friendly_name(self, proc: psutil.Process, cmdline_str: str, server_type: str,
                       vscode_extension: Optional[str]) -> Optional[str]:
        """A plain-English name for what this process is (Isaac 12/2: "I'd really like things labeled properly")."""
        import re
        if server_type == SERVER_TYPE_STREAMDECK:
            where = cmdline_str + ' ' + (self._get_cwd_via_lsof(proc.pid) or '')
            m = re.search(r'([A-Za-z0-9._-]+)\.sdPlugin', where, re.IGNORECASE)
            if not m:
                return 'Stream Deck plugin'
            plugin_id = m.group(1)
            name = None
            manifest = os.path.expanduser(
                f'~/Library/Application Support/com.elgato.StreamDeck/Plugins/{plugin_id}.sdPlugin/manifest.json')
            try:
                import json
                with open(manifest, encoding='utf-8') as f:
                    name = json.load(f).get('Name')
            except Exception:
                name = None  # some Elgato manifests aren't plain text
            if not name:
                # com.elgato.streamlabs-desktop -> "Streamlabs Desktop"
                name = plugin_id.split('.')[-1].replace('-', ' ').replace('_', ' ').title()
            return f'Stream Deck plugin: {name}'
        if server_type == SERVER_TYPE_VSCODE:
            if vscode_extension and vscode_extension != 'Extension':
                return f'VS Code: {vscode_extension} (extension)'
            if 'Code Helper (Plugin)' in cmdline_str:
                return 'VS Code: extension host (runs your extensions)'
            if '--type=utility' in cmdline_str:
                return 'VS Code: background services'
            return 'VS Code helper'
        return None

    def _get_cwd_via_lsof(self, pid: int) -> Optional[str]:
        """Get process cwd using lsof (works when psutil fails on macOS)"""
        try:
            result = subprocess.run(
                ['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'],
                capture_output=True,
                text=True,
                timeout=2
            )
            if result.returncode == 0:
                for line in result.stdout.split('\n'):
                    if line.startswith('n') and len(line) > 1:
                        path = line[1:]  # Remove 'n' prefix
                        if path and path != '/':
                            return path
            return None
        except Exception:
            return None

    def _looks_like_project(self, path: str) -> bool:
        """Check if path looks like a project root (has package.json, .git, etc.)"""
        try:
            return any(os.path.exists(os.path.join(path, marker)) for marker in PROJECT_MARKERS)
        except Exception:
            return False

    def _extract_project_name(self, cwd: str) -> Optional[str]:
        """Extract project name from cwd, skipping build/output folders like 'dist'"""
        home = os.path.expanduser('~')
        if not cwd or cwd == '/' or cwd == home:
            return None

        # Walk up the path until we find a real project folder
        path = cwd
        for _ in range(5):  # Max 5 levels up
            folder_name = os.path.basename(path)

            # If this folder is NOT a build folder, check if it's a project
            if folder_name.lower() not in BUILD_FOLDERS:
                if self._looks_like_project(path):
                    return folder_name

            # Go up one level
            parent = os.path.dirname(path)
            if parent == path or parent == '/' or parent == home:
                break
            path = parent

        # Fallback: just return the deepest non-build folder
        path = cwd
        for _ in range(5):
            folder_name = os.path.basename(path)
            if folder_name.lower() not in BUILD_FOLDERS:
                return folder_name
            parent = os.path.dirname(path)
            if parent == path or parent == '/' or parent == home:
                break
            path = parent

        return None

    def _get_project_name(self, proc: psutil.Process) -> Optional[str]:
        """Get project folder name - try multiple methods"""
        # Method 1: psutil cwd (fast but often fails on macOS)
        try:
            cwd = proc.cwd()
            if cwd:
                result = self._extract_project_name(cwd)
                if result:
                    return result
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            pass

        # Method 2: lsof fallback (reliable on macOS)
        try:
            cwd = self._get_cwd_via_lsof(proc.pid)
            if cwd:
                result = self._extract_project_name(cwd)
                if result:
                    return result
        except Exception:
            pass

        # Method 3: Try parent's cwd via lsof
        try:
            parent = proc.parent()
            if parent:
                cwd = self._get_cwd_via_lsof(parent.pid)
                if cwd:
                    result = self._extract_project_name(cwd)
                    if result:
                        return result
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            pass

        return None

    def _get_process_info(self, proc: psutil.Process, port: int, parent_pid: Optional[int] = None) -> Optional[ServerInfo]:
        """Extract all info from a process and create a ServerInfo"""
        try:
            pid = proc.pid

            # Get or create cached Process object for CPU tracking
            if pid not in self.process_cpu_cache:
                self.process_cpu_cache[pid] = proc

            # Get command line
            cmdline = proc.cmdline()
            if not cmdline:
                return None
            cmdline_str = ' '.join(cmdline)

            # Get CPU percentage (non-blocking)
            try:
                cpu_percent = self.process_cpu_cache[pid].cpu_percent(interval=None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                cpu_percent = 0.0

            # Get memory usage in MB
            try:
                memory_mb = proc.memory_info().rss / (1024 * 1024)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                memory_mb = 0.0

            # Get CPU time in minutes (user + system)
            try:
                cpu_times = proc.cpu_times()
                cpu_time_mins = (cpu_times.user + cpu_times.system) / 60
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                cpu_time_mins = 0.0

            # Get start time
            try:
                start_time = proc.create_time()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                start_time = None

            # Detect framework, project name, and server type
            framework = self._detect_framework(cmdline_str)
            project_name = self._get_project_name(proc)
            server_type = self._detect_server_type(proc, cmdline_str)

            # Get VS Code extension name if this is a VS Code process
            vscode_extension = None
            if server_type == SERVER_TYPE_VSCODE:
                vscode_extension = self._get_vscode_extension_name(proc, cmdline_str)
            friendly_name = self._friendly_name(proc, cmdline_str, server_type, vscode_extension)

            return ServerInfo(
                pid=pid,
                port=port,
                name=proc.name(),
                cmdline=cmdline_str[:100],  # Truncate for display
                cpu_percent=round(cpu_percent, 1),
                memory_mb=round(memory_mb, 1),
                cpu_time_mins=round(cpu_time_mins, 1),
                start_time=start_time,
                parent_pid=parent_pid,
                framework=framework,
                project_name=project_name,
                server_type=server_type,
                child_count=0,  # Will be set later for parents
                vscode_extension=vscode_extension,
                friendly_name=friendly_name,
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return None

    def _get_listening_port(self, proc: psutil.Process) -> Optional[int]:
        """Get the listening port for a process, if any"""
        try:
            connections = proc.connections()
            for conn in connections:
                if conn.status == 'LISTEN' and conn.laddr:
                    port = conn.laddr.port
                    if port in self.common_ports or port >= 3000:
                        return port
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            # OSError (e.g. errno 38 ENOTSOCK) can occur on modern macOS when
            # querying connections for certain processes; skip them gracefully.
            pass
        return None

    def find_dev_servers(self) -> List[ServerInfo]:
        """Scan for active development servers, including child processes"""
        servers = []
        seen_pids = set()
        parent_children_map: Dict[int, List[ServerInfo]] = {}  # Track children per parent

        # NOTE: do NOT request 'connections' here — batch-fetching it makes psutil
        # raise OSError(errno 38) on modern macOS and aborts the entire scan.
        # The listening port is fetched per-process via _get_listening_port() instead.
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                pid = proc.info['pid']

                # Skip if we've already seen this process
                if pid in seen_pids:
                    continue

                # Get command line
                cmdline = proc.info.get('cmdline')
                if not cmdline:
                    continue

                cmdline_str = ' '.join(cmdline).lower()

                # Check if it matches dev server patterns
                is_dev_server = any(pattern in cmdline_str for pattern in self.dev_patterns)

                if not is_dev_server:
                    continue

                # Check if this process has a listening port
                port = self._get_listening_port(proc)

                if port:
                    # This is a parent server with a port
                    server_info = self._get_process_info(proc, port, parent_pid=None)
                    if server_info:
                        servers.append(server_info)
                        seen_pids.add(pid)
                        parent_children_map[pid] = []

                        # Now scan for child processes
                        try:
                            children = proc.children(recursive=True)
                            for child in children:
                                if child.pid in seen_pids:
                                    continue

                                child_port = self._get_listening_port(child)
                                if child_port:
                                    child_info = self._get_process_info(child, child_port, parent_pid=pid)
                                    if child_info:
                                        servers.append(child_info)
                                        seen_pids.add(child.pid)
                                        parent_children_map[pid].append(child_info)
                        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                            pass

            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        # Update child counts for parent servers
        for server in servers:
            if server.parent_pid is None and server.pid in parent_children_map:
                server.child_count = len(parent_children_map[server.pid])

        # Clean up dead processes from cache
        active_pids = {s.pid for s in servers}
        self.process_cpu_cache = {pid: proc for pid, proc in self.process_cpu_cache.items()
                                   if pid in active_pids}

        # Sort: parents by port, then children directly after their parent
        # Build a sorted list with children grouped under parents
        parents = [s for s in servers if s.parent_pid is None]
        parents.sort(key=lambda s: s.port)

        sorted_servers = []
        for parent in parents:
            sorted_servers.append(parent)
            # Add all children of this parent immediately after
            children = [s for s in servers if s.parent_pid == parent.pid]
            children.sort(key=lambda s: s.port)
            sorted_servers.extend(children)

        return sorted_servers

    @rumps.clicked("Refresh Now")
    def manual_refresh(self, _):
        """Manually refresh server list"""
        self.refresh_servers(None)
        rumps.notification(
            title="Devibe",
            subtitle="Refreshed",
            message=f"Found {len(self.servers)} active server(s)"
        )

    def _format_memory(self, memory_mb: float) -> str:
        """Format memory for display"""
        if memory_mb >= 1024:
            return f"{memory_mb/1024:.1f}GB"
        else:
            return f"{memory_mb:.0f}MB"

    def _build_server_label(self, server: ServerInfo) -> str:
        """Build a descriptive label for a server"""
        parts = []

        # Icon and port
        if server.parent_pid is not None:
            parts.append(f"  └─ :{server.port}")  # Indented for children
        else:
            parts.append(f":{server.port}")

        # Helpers: their plain-English name says it all
        if server.friendly_name:
            parts[-1] = server.friendly_name if server.parent_pid is None else f"  └─ {server.friendly_name}"
        # Server type label - special handling for VS Code
        elif server.server_type == SERVER_TYPE_VSCODE:
            # Show "VS Code - Pylance" format
            if server.vscode_extension:
                parts.append(f"- VS Code - {server.vscode_extension}")
            else:
                parts.append("- VS Code")
        else:
            # Normal server type label
            parts.append(f"- {server.type_label}")

            # Framework and/or project name (not for VS Code)
            name_parts = []
            if server.framework:
                name_parts.append(server.framework)
            if server.project_name:
                name_parts.append(f"({server.project_name})")
            if name_parts:
                parts.append(f"| {' '.join(name_parts)}")

        # Memory
        parts.append(f"| {self._format_memory(server.memory_mb)}")

        # CPU
        parts.append(f"| {server.cpu_percent}% CPU")

        # Port (where it listens) after the name, for helpers
        if server.friendly_name:
            parts.append(f"| port {server.port}")

        # Age if stale
        age = server.age_display
        if age:
            parts.append(f"| {age}")

        # Stale indicator
        if server.is_stale:
            parts.append("[STALE]")

        return " ".join(parts)

    def _set_status_icons(self, n_chats: int, n_dev: int, n_agents: int, stale: int, cpu: float) -> bool:
        """Icons + numbers in the menu bar. False until the status item exists (then plain text)."""
        try:
            button = self._nsapp.nsstatusitem.button()
        except Exception:
            return False
        if button is None:
            return False
        ink = NSColor.labelColor()  # follows the menu bar's light/dark look at draw time
        attrs = {NSFontAttributeName: NSFont.menuBarFontOfSize_(0), NSForegroundColorAttributeName: ink}
        title = NSMutableAttributedString.alloc().init()

        def text(t):
            title.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(t, attrs))

        for img, n in ((symbol_image('bubble.left', 13, ink), n_chats),
                       (symbol_image('server.rack', 13, ink), n_dev),
                       (robot_image(15, ink), n_agents)):
            if img is not None:
                title.appendAttributedString_(attach(img))
            text(f" {n}   ")
        if stale:
            warn = symbol_image('exclamationmark.triangle', 12, ink)
            if warn is not None:
                title.appendAttributedString_(attach(warn))
            text(f" {stale}   ")
        text(f"{cpu:.0f}%")
        button.setImage_(None)
        button.setAttributedTitle_(title)
        return True

    def _build_kill_label(self, server: ServerInfo) -> str:
        """Build the kill button label"""
        if server.server_type == SERVER_TYPE_STREAMDECK:
            # Stream Deck relaunches its plugins within ~2 s, so a stop is really a restart.
            # To turn one off for good, uninstall it in the Stream Deck app.
            return f"     Restart {server.friendly_name}"
        if server.friendly_name:
            # Named after what it stops, so two helpers on the same port never collide in the menu.
            return f"     Stop {server.friendly_name}"
        if server.parent_pid is not None:
            # Child server - surgical kill
            return f"     Kill :{server.port} only"
        elif server.child_count > 0:
            # Parent with children - cascade kill
            return f"  Kill :{server.port} (+ {server.child_count} children)"
        else:
            # Standalone server
            return f"  Kill :{server.port}"

    def refresh_servers(self, _):
        """Refresh the list of servers and update menu"""
        self.chats = self.find_chats()
        chat_owned = set()
        for c in self.chats:
            chat_owned |= c['descendants']
        all_servers = self.find_dev_servers()
        # Servers a chat started are shown under that chat, not in the loose list
        self.chat_servers = {s.pid: s for s in all_servers if s.pid in chat_owned}
        visible = [s for s in all_servers if s.pid not in chat_owned]
        self.hidden_servers = [s for s in visible if s.friendly_name and s.friendly_name in self.hidden]
        self.servers = [s for s in visible if not (s.friendly_name and s.friendly_name in self.hidden)]

        # Calculate total CPU
        total_cpu = sum(s.cpu_percent for s in self.servers)
        count = len(self.servers)

        # Count stale servers
        stale_count = sum(1 for s in self.servers if s.is_stale)

        n_chats = len(self.chats)
        n_dev = sum(1 for s in self.servers if not s.is_helper) + len(self.chat_servers)
        stale_txt = f" ({stale_count} stale)" if stale_count else ""
        n_agents = sum(1 for c in self.chats for a in c['agents'] if a['running'])

        # Menu bar: [chat] chats  [server] dev servers  [robot] agents working now  | CPU
        if True:
            if not self._set_status_icons(n_chats, n_dev, n_agents, stale_count, total_cpu):
                self.title = f"{n_chats} chats · {n_dev} servers · {n_agents} agents{stale_txt} | {total_cpu:.0f}%"
        elif self.use_custom_icon:
            # Custom icon format: "2 | 45%"
            if count > 0:
                if stale_count > 0:
                    self.title = f"{count} ({stale_count}⚠️) | {total_cpu:.0f}%"
                else:
                    self.title = f"{count} | {total_cpu:.0f}%"
            else:
                self.title = ""
        else:
            # Emoji format: "🔴 2 | 45%"
            if count == 0:
                self.title = "🌐 0"
            else:
                if stale_count > 0:
                    self.title = f"🔴 {count} ({stale_count}⚠️) | {total_cpu:.0f}%"
                else:
                    self.title = f"🔴 {count} | {total_cpu:.0f}%"

        # Clear and rebuild menu
        self.menu.clear()

        # ---- Claude chats (read-only: no stop buttons, so a chat can never be killed by accident)
        self.menu.add(rumps.MenuItem(f"CLAUDE CHATS ({n_chats})", callback=None))
        if not self.chats:
            self.menu.add(rumps.MenuItem("   No Claude chats running", callback=None))
        for c in self.chats:
            dot_color, status = STATUS_DOTS.get(c['status'], ('systemGrayColor', c['status'] or ''))
            where = c['project'] + (f" ({c['branch']})" if c['branch'] else '')
            running = [a for a in c['agents'] if a['running']]
            agents_txt = f" · {len(running)} agent{'s' if len(running) != 1 else ''}" if running else ''
            item = rumps.MenuItem(f"{c['name']} · {where} · {status}{agents_txt}")
            set_item_image(item, symbol_image('bubble.left', 13))
            self._chat_title(item, c['name'], where, dot_color, status, len(running))
            home = os.path.expanduser('~')
            folder_item = rumps.MenuItem(f"Folder: {c['cwd'].replace(home, '~')}", callback=None)
            set_item_image(folder_item, symbol_image('folder', 12))
            item.add(folder_item)
            host_item = rumps.MenuItem(f"Running in: {c['host']} · for {self._age(c['started'])} · {self._format_memory(c['memory_mb'])}", callback=None)
            set_item_image(host_item, symbol_image('macwindow', 12))
            item.add(host_item)
            item.add(rumps.separator)
            done = [a for a in c['agents'] if not a['running']]
            agents_head = rumps.MenuItem(f"Agents working now ({len(running)})" + (f" · {len(done)} finished earlier" if done else ''), callback=None)
            set_item_image(agents_head, robot_image(14))
            item.add(agents_head)
            for a in running:
                indent = "   " * (a['depth'] - 1)
                kind = f" · {a['type']}" if a['type'] and a['type'] != 'general-purpose' else ''
                agent_item = rumps.MenuItem(f"{indent}{a['description']}{kind} · {self._age(a['started'])}", callback=None)
                set_item_image(agent_item, robot_image(13))
                item.add(agent_item)
            item.add(rumps.separator)
            tools_head = rumps.MenuItem(f"Tools this chat uses ({len(c['tools'])}): stopping them would break the chat", callback=None)
            set_item_image(tools_head, symbol_image('wrench.and.screwdriver', 12))
            item.add(tools_head)
            for name, mem in c['tools']:
                item.add(rumps.MenuItem(f"   {name} · {self._format_memory(mem)}", callback=None))
            if c['servers']:
                item.add(rumps.separator)
                item.add(rumps.MenuItem("Dev servers this chat started:", callback=None))
                for pid, port in c['servers']:
                    srv = self.chat_servers.get(pid)
                    label = f"   :{port}" + (f" {srv.framework}" if srv and srv.framework else '')
                    item.add(rumps.MenuItem(label, callback=None))
                    if srv:
                        stop_item = rumps.MenuItem(f"      Stop :{port}", callback=lambda sender, s=srv: self.kill_server(s))
                        set_item_image(stop_item, symbol_image('stop.circle', 12))
                        item.add(stop_item)
            self.menu.add(item)
        self.menu.add(rumps.separator)

        if count == 0:
            self.menu.add(rumps.MenuItem("No active servers detected", callback=None))
        else:
            # Two sections: what YOU started vs. pieces of other apps
            dev = [s for s in self.servers if not s.is_helper]
            helpers = [s for s in self.servers if s.is_helper]
            ordered = []
            if dev:
                ordered.append(("DEV SERVERS (things you started)", dev))
            else:
                self.menu.add(rumps.MenuItem("No dev servers running", callback=None))
                self.menu.add(rumps.separator)
            if helpers:
                ordered.append(("BACKGROUND HELPERS (part of Stream Deck / VS Code; they restart with their app)", helpers))
            flat = []
            for header, group in ordered:
                flat.append(header)
                flat.extend(group)
            for server in flat:
                if isinstance(server, str):
                    self.menu.add(rumps.MenuItem(server, callback=None))
                    continue
                # Create readable server label with all info
                server_label = self._build_server_label(server)
                server_menu = rumps.MenuItem(server_label)
                if server.parent_pid is None:
                    set_item_image(server_menu, symbol_image(SERVER_TYPE_SYMBOLS.get(server.server_type, 'server.rack'), 13))

                # Add kill button for this specific server
                kill_label = self._build_kill_label(server)
                kill_item = rumps.MenuItem(
                    kill_label,
                    callback=lambda sender, s=server: self.kill_server(s)
                )
                set_item_image(kill_item, symbol_image('arrow.clockwise' if server.server_type == SERVER_TYPE_STREAMDECK else 'stop.circle', 12))

                self.menu.add(server_menu)
                self.menu.add(kill_item)
                if server.is_helper and server.friendly_name:
                    hide_item = rumps.MenuItem(
                        f"     Hide {server.friendly_name} from this list",
                        callback=lambda sender, n=server.friendly_name: self.hide(n))
                    set_item_image(hide_item, symbol_image('eye.slash', 12))
                    self.menu.add(hide_item)
                self.menu.add(rumps.separator)

            # "Kill All" only touches dev servers, never Stream Deck / VS Code helpers
            if dev:
                kill_all = rumps.MenuItem(f"Kill All Dev Servers ({len(dev)})", callback=self.kill_all_servers)
                set_item_image(kill_all, symbol_image('exclamationmark.triangle', 13))
                self.menu.add(kill_all)
                self.menu.add(rumps.separator)

        # Hidden helpers: still running, just not listed. Click one to show it again.
        hidden_names = sorted({s.friendly_name for s in self.hidden_servers} | self.hidden)
        if hidden_names:
            hidden_menu = rumps.MenuItem(f"Hidden ({len(hidden_names)}): still running, click to show again")
            set_item_image(hidden_menu, symbol_image('eye.slash', 13))
            for n in hidden_names:
                running = any(s.friendly_name == n for s in self.hidden_servers)
                hidden_menu.add(rumps.MenuItem(f"{n}{'' if running else ' (not running)'}",
                                               callback=lambda sender, n=n: self.unhide(n)))
            self.menu.add(hidden_menu)
            self.menu.add(rumps.separator)

        # Add refresh option
        refresh_item = rumps.MenuItem("Refresh Now", callback=self.manual_refresh)
        set_item_image(refresh_item, symbol_image('arrow.clockwise', 13))
        self.menu.add(refresh_item)

        # Add quit option
        self.menu.add(rumps.separator)
        self.menu.add(rumps.MenuItem("Quit Devibe", callback=rumps.quit_application))

    def kill_server(self, server: ServerInfo):
        """Kill a server process. Parents cascade to children; children are killed surgically."""
        killed_count = 0
        try:
            proc = psutil.Process(server.pid)

            if server.parent_pid is None:
                # This is a PARENT - kill all children first, then the parent
                try:
                    children = proc.children(recursive=True)
                    # Kill children in reverse order (deepest first)
                    for child in reversed(children):
                        try:
                            child.kill()  # SIGKILL
                            killed_count += 1
                        except psutil.NoSuchProcess:
                            pass
                except psutil.NoSuchProcess:
                    pass

                # Kill the parent
                proc.kill()  # SIGKILL
                killed_count += 1

                # Wait briefly for cleanup
                try:
                    proc.wait(timeout=2)
                except psutil.TimeoutExpired:
                    pass

                if server.child_count > 0:
                    message = f"Stopped server on port {server.port} (+ {server.child_count} children)"
                else:
                    message = f"Stopped server on port {server.port}"
            else:
                # This is a CHILD - only kill this specific process
                proc.kill()  # SIGKILL
                killed_count += 1

                try:
                    proc.wait(timeout=2)
                except psutil.TimeoutExpired:
                    pass

                message = f"Stopped child server on port {server.port}"

            rumps.notification(
                title="Devibe",
                subtitle="Server Killed",
                message=message
            )
            # Refresh immediately
            self.refresh_servers(None)

        except psutil.NoSuchProcess:
            rumps.notification(
                title="Devibe",
                subtitle="Error",
                message=f"Server (PID {server.pid}) no longer exists"
            )
            self.refresh_servers(None)
        except psutil.AccessDenied:
            rumps.notification(
                title="Devibe",
                subtitle="Error",
                message=f"Permission denied to kill PID {server.pid}"
            )

    def kill_all_servers(self, _):
        """Kill all detected servers using force kill"""
        targets = [s for s in self.servers if not s.is_helper]
        if not targets:
            return

        count = len(targets)

        # Show confirmation
        response = rumps.alert(
            title="Kill All Servers?",
            message=f"This will force-stop all {count} dev server(s). Stream Deck and VS Code helpers are left alone. Are you sure?",
            ok="Kill All",
            cancel="Cancel"
        )

        if response == 1:  # User clicked "Kill All"
            killed = 0
            # Kill parents first (which will cascade to children), then any remaining
            # Sort so parents come first
            servers_to_kill = sorted(targets, key=lambda s: (s.parent_pid is not None, s.pid))

            killed_pids = set()
            for server in servers_to_kill:
                if server.pid in killed_pids:
                    continue  # Already killed as part of a parent cascade

                try:
                    proc = psutil.Process(server.pid)

                    if server.parent_pid is None:
                        # Parent - kill children first
                        try:
                            children = proc.children(recursive=True)
                            for child in reversed(children):
                                try:
                                    child.kill()
                                    killed += 1
                                    killed_pids.add(child.pid)
                                except psutil.NoSuchProcess:
                                    pass
                        except psutil.NoSuchProcess:
                            pass

                    # Kill the server itself
                    proc.kill()
                    killed += 1
                    killed_pids.add(server.pid)

                    try:
                        proc.wait(timeout=1)
                    except psutil.TimeoutExpired:
                        pass

                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            rumps.notification(
                title="Devibe",
                subtitle="Servers Killed",
                message=f"Force-stopped {killed} process(es)"
            )

            # Refresh immediately
            self.refresh_servers(None)


def main():
    """Entry point for the application"""
    DevibeApp().run()


if __name__ == "__main__":
    main()
