"""Opt-in per-user login updater for Deadlock Full Search."""
from __future__ import annotations

import csv
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import searchmod

ROOT = Path(__file__).resolve().parent
LOG = ROOT / 'startup.log'
NAME = 'Deadlock Full Search updater'
GAME_PROCESSES = {'deadlock.exe', 'project8.exe', 'citadel.exe'}


def startup_path():
    if sys.platform == 'win32':
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders') as key:
            folder, _ = winreg.QueryValueEx(key, 'Startup')
        return Path(folder) / (NAME + '.cmd')
    if sys.platform.startswith('linux'):
        config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
        if not config.is_absolute():
            raise ValueError('XDG_CONFIG_HOME must be an absolute path')
        return config / 'autostart' / 'deadlock-full-search-updater.desktop'
    raise ValueError('Automatic login updates are supported on Windows and Linux only')


def desktop_arg(value):
    if '\n' in value or '\r' in value:
        raise ValueError('Newlines in executable paths are not supported')
    value = value.replace('%', '%%').replace('\\', '\\\\\\\\')
    for char in ('"', '$', '`'):
        value = value.replace(char, '\\\\' + char)
    return '"' + value + '"'


def startup_content():
    python = str(Path(sys.executable).resolve())
    script = str(ROOT / 'searchmod.py')
    if sys.platform == 'win32':
        def batch_arg(value):
            if any(c in value for c in '"\r\n'):
                raise ValueError('Invalid character in startup executable path')
            return '"' + value.replace('%', '%%') + '"'
        return ('@echo off\r\n'
                'chcp 65001 >nul\r\n'
                'title Deadlock Full Search - login updater\r\n'
                'setlocal DisableDelayedExpansion\r\n'
                f'{batch_arg(python)} {batch_arg(script)} startup --run\r\n'
                'if errorlevel 1 (\r\n'
                '  echo Deadlock Full Search update failed. See startup.log in the repository.\r\n'
                '  pause\r\n'
                ')\r\n').encode('utf-8')
    if sys.platform.startswith('linux'):
        command = ' '.join(desktop_arg(x) for x in (python, script, 'startup', '--run'))
        return ('[Desktop Entry]\nType=Application\n'
                f'Name={NAME}\n'
                'Comment=Update Deadlock item search at login\n'
                f'Exec={command}\nTerminal=false\n').encode('utf-8')
    raise ValueError('Automatic login updates are supported on Windows and Linux only')


def enable():
    path = startup_path()
    content = startup_content()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        f = path.open('xb')
    except FileExistsError:
        if path.read_bytes() != content:
            raise ValueError(f'Startup entry already exists and is not this installation: {path}')
        print('Login updater already enabled:', path)
        return
    try:
        with f:
            f.write(content)
    except OSError:
        path.unlink()
        raise
    print('Login updater enabled:', path)
    print('It downloads item data and installs the search update at login.')


def disable():
    path = startup_path()
    if not path.exists():
        print('Login updater is not enabled:', path)
        return
    if path.read_bytes() != startup_content():
        raise ValueError(f'Startup entry was changed or belongs to another installation: {path}')
    path.unlink()
    print('Login updater disabled:', path)


def game_running():
    if sys.platform == 'win32':
        result = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], check=True,
                                capture_output=True, text=True, timeout=30)
        return any(row and row[0].lower() in GAME_PROCESSES for row in csv.reader(result.stdout.splitlines()))
    if sys.platform.startswith('linux'):
        for path in Path('/proc').iterdir():
            if not path.name.isdigit():
                continue
            try:
                name = (path / 'comm').read_text(encoding='utf-8').strip().lower()
            except FileNotFoundError:
                continue
            if name in GAME_PROCESSES:
                return True
        return False
    raise ValueError('Automatic login updates are supported on Windows and Linux only')


def update(log):
    if game_running():
        raise RuntimeError('Deadlock is running; close it before updating')
    print('Downloading item data...', file=log, flush=True)
    rows = json.loads(searchmod.download(searchmod.API))
    if game_running():
        raise RuntimeError('Deadlock started during the update; refusing to install')
    print('Installing updated search...', file=log, flush=True)
    with redirect_stdout(log):
        searchmod.install(fresh_rows=rows)
    print('Update complete.', file=log, flush=True)


def run():
    with LOG.open('w', encoding='utf-8') as log:
        try:
            update(log)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
            print(f'Update failed: {error}', file=log, flush=True)
            print(f'Deadlock Full Search update failed: {error}. See {LOG}', file=sys.stderr)
            notifier = shutil.which('notify-send') if sys.platform.startswith('linux') else None
            if notifier:
                try:
                    result = subprocess.run([notifier, NAME, f'Update failed. See {LOG}'],
                                            stdout=log, stderr=subprocess.STDOUT, timeout=10)
                    if result.returncode:
                        print(f'Desktop notification failed: exit {result.returncode}', file=log)
                except (OSError, subprocess.SubprocessError) as notification_error:
                    print(f'Desktop notification failed: {notification_error}', file=log)
            return False
    print(f'Deadlock Full Search update complete. Log: {LOG}')
    return True
