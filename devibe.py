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

SERVER_TYPE_ICONS = {
    SERVER_TYPE_CLAUDE: '🤖',
    SERVER_TYPE_PREVIEW: '🌐',
    SERVER_TYPE_API: '⚡',
    SERVER_TYPE_VSCODE: '🖥️',
    SERVER_TYPE_OTHER: '📦',
}

SERVER_TYPE_LABELS = {
    SERVER_TYPE_CLAUDE: 'Claude Code',
    SERVER_TYPE_PREVIEW: 'Live Preview',
    SERVER_TYPE_API: 'API Server',
    SERVER_TYPE_VSCODE: 'VS Code',
    SERVER_TYPE_OTHER: 'Dev Server',
}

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

    @property
    def is_stale(self) -> bool:
        """Check if this server might be a zombie/stale process"""
        # Stale if: >24hrs old OR >120min CPU time OR >2GB memory
        # Thresholds set higher to avoid false positives with modern dev servers
        if self.start_time:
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
        super(DevibeApp, self).__init__("Devibe", "🌐 0")
        self.servers: List[ServerInfo] = []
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
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
        return None

    def find_dev_servers(self) -> List[ServerInfo]:
        """Scan for active development servers, including child processes"""
        servers = []
        seen_pids = set()
        parent_children_map: Dict[int, List[ServerInfo]] = {}  # Track children per parent

        for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'connections']):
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
            parts.append(f"{server.type_icon} :{server.port}")

        # Server type label - special handling for VS Code
        if server.server_type == SERVER_TYPE_VSCODE:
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

        # Age if stale
        age = server.age_display
        if age:
            parts.append(f"| {age}")

        # Stale indicator
        if server.is_stale:
            parts.append("[STALE]")

        return " ".join(parts)

    def _build_kill_label(self, server: ServerInfo) -> str:
        """Build the kill button label"""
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
        self.servers = self.find_dev_servers()

        # Calculate total CPU
        total_cpu = sum(s.cpu_percent for s in self.servers)
        count = len(self.servers)

        # Count stale servers
        stale_count = sum(1 for s in self.servers if s.is_stale)

        # Update menu bar title
        if self.use_custom_icon:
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

        if count == 0:
            self.menu.add(rumps.MenuItem("No active servers detected", callback=None))
        else:
            # Add server list
            for server in self.servers:
                # Create readable server label with all info
                server_label = self._build_server_label(server)
                server_menu = rumps.MenuItem(server_label)

                # Add kill button for this specific server
                kill_label = self._build_kill_label(server)
                kill_item = rumps.MenuItem(
                    kill_label,
                    callback=lambda sender, s=server: self.kill_server(s)
                )

                self.menu.add(server_menu)
                self.menu.add(kill_item)
                self.menu.add(rumps.separator)

            # Add "Kill All" option at the bottom
            self.menu.add(rumps.MenuItem(f"⚠️  Kill All Servers ({count} total)", callback=self.kill_all_servers))
            self.menu.add(rumps.separator)

        # Add refresh option
        self.menu.add(rumps.MenuItem("Refresh Now", callback=self.manual_refresh))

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
        if not self.servers:
            return

        count = len(self.servers)

        # Show confirmation
        response = rumps.alert(
            title="Kill All Servers?",
            message=f"This will force-stop all {count} detected server(s). Are you sure?",
            ok="Kill All",
            cancel="Cancel"
        )

        if response == 1:  # User clicked "Kill All"
            killed = 0
            # Kill parents first (which will cascade to children), then any remaining
            # Sort so parents come first
            servers_to_kill = sorted(self.servers, key=lambda s: (s.parent_pid is not None, s.pid))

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
