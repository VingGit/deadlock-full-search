"""Opt-in per-user login updater for Deadlock Full Search."""
from __future__ import annotations

import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys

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
    print('It runs git pull --ff-only and installs the search update at login.')


def disable():
    path = startup_path()
    if not path.exists():
        print('Login updater is not enabled:', path)
        return
    if path.read_bytes() != startup_content():
        raise ValueError(f'Startup entry was changed or belongs to another installation: {path}')
    path.unlink()
    print('Login updater disabled:', path)


def check_repository():
    for args in (['rev-parse', '--show-toplevel'],
                 ['rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{upstream}']):
        try:
            result = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as error:
            raise ValueError('Timed out while checking the Git repository') from error
        if result.returncode:
            raise ValueError(f'A Git checkout with an upstream branch is required: {result.stderr.strip()}')
        if args[-1] == '--show-toplevel' and Path(result.stdout.strip()).resolve() != ROOT.resolve():
            raise ValueError('The repository root must be the directory containing searchmod.py')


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
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['GCM_INTERACTIVE'] = 'Never'
    status = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=normal'],
                            cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
    if status.returncode:
        raise RuntimeError(f'Cannot inspect repository: {status.stderr.strip()}')
    if status.stdout:
        raise RuntimeError('Repository has local changes; refusing to pull or install')
    print('Pulling repository updates...', file=log, flush=True)
    subprocess.run(['git', 'pull', '--ff-only'], cwd=ROOT, env=env, check=True,
                   stdout=log, stderr=subprocess.STDOUT, timeout=120)
    if game_running():
        raise RuntimeError('Deadlock started during the update; refusing to install')
    print('Installing updated search...', file=log, flush=True)
    subprocess.run([sys.executable, str(ROOT / 'searchmod.py'), 'install'],
                   cwd=ROOT, env=env, check=True, stdout=log, stderr=subprocess.STDOUT, timeout=120)
    print('Update complete.', file=log, flush=True)


def run():
    with LOG.open('w', encoding='utf-8') as log:
        try:
            update(log)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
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
