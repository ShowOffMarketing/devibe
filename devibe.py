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
from typing import List, Dict, Tuple

# Hide from Dock - menu bar only
import AppKit
info = AppKit.NSBundle.mainBundle().infoDictionary()
info["LSUIElement"] = "1"


class ServerInfo:
    """Represents information about a detected server process"""

    def __init__(self, pid: int, port: int, name: str, cmdline: str, cpu_percent: float = 0.0):
        self.pid = pid
        self.port = port
        self.name = name
        self.cmdline = cmdline
        self.cpu_percent = cpu_percent

    def __repr__(self):
        return f"ServerInfo(pid={self.pid}, port={self.port}, name={self.name}, cpu={self.cpu_percent}%)"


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

    def find_dev_servers(self) -> List[ServerInfo]:
        """Scan for active development servers"""
        servers = []
        seen_pids = set()

        for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'connections']):
            try:
                # Skip if we've already seen this process
                if proc.info['pid'] in seen_pids:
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

                # Get network connections
                connections = proc.connections()

                for conn in connections:
                    # Only look at listening TCP connections
                    if conn.status == 'LISTEN' and conn.laddr:
                        port = conn.laddr.port

                        # Filter to common dev ports or any port > 3000
                        if port in self.common_ports or port >= 3000:
                            # Get or create Process object for CPU tracking
                            pid = proc.info['pid']
                            if pid not in self.process_cpu_cache:
                                try:
                                    self.process_cpu_cache[pid] = psutil.Process(pid)
                                except psutil.NoSuchProcess:
                                    continue

                            # Get CPU percentage (non-blocking)
                            try:
                                cpu_percent = self.process_cpu_cache[pid].cpu_percent(interval=None)
                            except (psutil.NoSuchProcess, psutil.AccessDenied):
                                cpu_percent = 0.0

                            server = ServerInfo(
                                pid=pid,
                                port=port,
                                name=proc.info['name'],
                                cmdline=' '.join(cmdline[:3]),  # First 3 parts of command
                                cpu_percent=round(cpu_percent, 1)  # Round to 1 decimal
                            )
                            servers.append(server)
                            seen_pids.add(pid)
                            break  # Only count each process once

            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        # Clean up dead processes from cache
        active_pids = {s.pid for s in servers}
        self.process_cpu_cache = {pid: proc for pid, proc in self.process_cpu_cache.items()
                                   if pid in active_pids}

        # Sort by port number
        servers.sort(key=lambda s: s.port)
        return servers

    @rumps.clicked("Refresh Now")
    def manual_refresh(self, _):
        """Manually refresh server list"""
        self.refresh_servers(None)
        rumps.notification(
            title="Devibe",
            subtitle="Refreshed",
            message=f"Found {len(self.servers)} active server(s)"
        )

    def refresh_servers(self, _):
        """Refresh the list of servers and update menu"""
        self.servers = self.find_dev_servers()

        # Calculate total CPU
        total_cpu = sum(s.cpu_percent for s in self.servers)
        count = len(self.servers)

        # Update menu bar title
        if self.use_custom_icon:
            # Custom icon format: "2 | 45%"
            if count > 0:
                self.title = f"{count} | {total_cpu:.0f}%"
            else:
                self.title = ""
        else:
            # Emoji format: "🔴 2 | 45%"
            if count == 0:
                self.title = "🌐 0"
            else:
                self.title = f"🔴 {count} | {total_cpu:.0f}%"

        # Clear and rebuild menu
        self.menu.clear()

        if count == 0:
            self.menu.add(rumps.MenuItem("No active servers detected", callback=None))
        else:
            # Add server list
            for server in self.servers:
                # Create readable server name with CPU
                server_label = f":{server.port} - {server.name} ({server.cpu_percent}% CPU) PID {server.pid}"
                server_menu = rumps.MenuItem(server_label)

                # Add kill button for this specific server
                kill_item = rumps.MenuItem(
                    f"Kill server on port {server.port}",
                    callback=lambda sender, s=server: self.kill_server(s)
                )

                self.menu.add(server_menu)
                self.menu.add(kill_item)
                self.menu.add(rumps.separator)

            # Add "Kill All" option at the bottom
            self.menu.add(rumps.MenuItem("⚠️  Kill All Servers", callback=self.kill_all_servers))
            self.menu.add(rumps.separator)

        # Add refresh option
        self.menu.add(rumps.MenuItem("Refresh Now", callback=self.manual_refresh))

        # Add quit option
        self.menu.add(rumps.separator)
        self.menu.add(rumps.MenuItem("Quit Devibe", callback=rumps.quit_application))

    def kill_server(self, server: ServerInfo):
        """Kill a specific server process"""
        try:
            os.kill(server.pid, signal.SIGTERM)
            rumps.notification(
                title="Devibe",
                subtitle="Server Killed",
                message=f"Stopped server on port {server.port}"
            )
            # Refresh immediately
            self.refresh_servers(None)
        except ProcessLookupError:
            rumps.notification(
                title="Devibe",
                subtitle="Error",
                message=f"Server (PID {server.pid}) no longer exists"
            )
            self.refresh_servers(None)
        except PermissionError:
            rumps.notification(
                title="Devibe",
                subtitle="Error",
                message=f"Permission denied to kill PID {server.pid}"
            )

    def kill_all_servers(self, _):
        """Kill all detected servers"""
        if not self.servers:
            return

        count = len(self.servers)

        # Show confirmation
        response = rumps.alert(
            title="Kill All Servers?",
            message=f"This will stop all {count} detected server(s). Are you sure?",
            ok="Kill All",
            cancel="Cancel"
        )

        if response == 1:  # User clicked "Kill All"
            killed = 0
            for server in self.servers:
                try:
                    os.kill(server.pid, signal.SIGTERM)
                    killed += 1
                except (ProcessLookupError, PermissionError):
                    pass

            rumps.notification(
                title="Devibe",
                subtitle="Servers Killed",
                message=f"Stopped {killed} of {count} server(s)"
            )

            # Refresh immediately
            self.refresh_servers(None)


def main():
    """Entry point for the application"""
    DevibeApp().run()


if __name__ == "__main__":
    main()
