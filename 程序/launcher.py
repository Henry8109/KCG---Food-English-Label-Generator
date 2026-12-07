"""Start or reopen the local web app without tying it to a terminal window."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
import webbrowser

from workspace_paths import DEFAULT_DATA_DIR, WORKSPACE_ROOT


SOFTWARE = 'KCG食品英文标签生成器'
SOURCE_DIR = Path(__file__).resolve().parent
PORT = 8765
URL = f'http://127.0.0.1:{PORT}/'
RUN_DIR = WORKSPACE_ROOT / '运行记录'
LOG_PATH = RUN_DIR / '软件服务.log'
STATE_PATH = RUN_DIR / '服务状态.json'
DATA_DIR = Path(os.environ.get('FOOD_LABEL_DATA_DIR', str(DEFAULT_DATA_DIR))).expanduser().resolve()
OPENER = build_opener(ProxyHandler({}))


class LaunchError(Exception):
    pass


def service_status():
    """Read only the loopback service; proxy settings must not intercept it."""
    try:
        request = Request(URL + 'api/status', headers={'Accept': 'application/json'})
        with OPENER.open(request, timeout=0.45) as response:
            if response.status != 200:
                return None
            status = json.loads(response.read(65536))
        return status if isinstance(status, dict) else None
    except (URLError, OSError, ValueError):
        return None


def same_workspace(status):
    if not status or status.get('software') != SOFTWARE:
        return False
    try:
        return Path(status['workspaceRoot']).expanduser().resolve() == WORKSPACE_ROOT.resolve()
    except (KeyError, TypeError, ValueError, OSError):
        return False


def same_data_dir(status):
    try:
        return Path(status['dataDir']).expanduser().resolve() == DATA_DIR
    except (KeyError, TypeError, ValueError, OSError):
        return False


def port_in_use():
    try:
        with socket.create_connection(('127.0.0.1', PORT), timeout=0.3):
            return True
    except OSError:
        return False


def read_state():
    try:
        state = json.loads(STATE_PATH.read_text(encoding='utf-8'))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(pid, state='running'):
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        'software': SOFTWARE,
        'pid': pid,
        'url': URL,
        'workspaceRoot': str(WORKSPACE_ROOT),
        'dataDir': str(DATA_DIR),
        'sourceDir': str(SOURCE_DIR),
        'logPath': str(LOG_PATH),
        'state': state,
        'updatedAt': datetime.now(timezone.utc).isoformat(),
    }
    temporary = STATE_PATH.with_name(STATE_PATH.name + f'.{os.getpid()}.tmp')
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, STATE_PATH)
    finally:
        temporary.unlink(missing_ok=True)


def valid_pid(value):
    return type(value) is int and value > 0 and value != os.getpid()


def stop_owned_service(status):
    """A matching HTTP identity and matching tracked PID are both required."""
    state = read_state()
    pid = status.get('pid')
    if (not same_workspace(status) or not same_workspace(state)
            or not valid_pid(pid) or state.get('pid') != pid):
        raise LaunchError('无法确认正在运行的服务归属，请先关闭原来的软件服务，再重新启动。')
    # Check the live identity again immediately before sending a signal.
    current = service_status()
    if not same_workspace(current) or current.get('pid') != pid:
        raise LaunchError('服务状态已变化，未执行重启。请再次启动软件。')
    try:
        if os.name == 'nt':
            result = subprocess.run(
                ['taskkill', '/PID', str(pid), '/F'],
                capture_output=True, timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode:
                raise LaunchError('无法停止原来的软件服务，请关闭后再重新启动。')
        else:
            os.kill(pid, signal.SIGTERM)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError('无法停止原来的软件服务，请关闭后再重新启动。') from exc
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if not port_in_use():
            return
        time.sleep(0.1)
    raise LaunchError('原服务尚未退出，请稍后再次启动软件。')


def start_service():
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment['FOOD_LABEL_WORKSPACE_DIR'] = str(WORKSPACE_ROOT)
    environment['FOOD_LABEL_DATA_DIR'] = str(DATA_DIR)
    environment['PYTHONUNBUFFERED'] = '1'
    frozen = getattr(sys, 'frozen', False)
    if frozen:
        environment['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    command = ([sys.executable, '--serve'] if frozen else
               [sys.executable, str(SOURCE_DIR / 'app.py')])
    options = {'start_new_session': True} if os.name != 'nt' else {
        'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    }
    with LOG_PATH.open('ab', buffering=0) as log:
        log.write(('\n=== ' + datetime.now().astimezone().isoformat()
                   + ' 启动 ' + SOFTWARE + ' ===\n').encode('utf-8'))
        child = subprocess.Popen(
            command + ['--port', str(PORT), '--no-browser'],
            cwd=SOURCE_DIR, env=environment, stdin=subprocess.DEVNULL,
            stdout=log, stderr=log, close_fds=True, **options,
        )
    write_state(child.pid, 'starting')
    # Cold-starting a bundled Windows executable can involve antivirus scanning.
    deadline = time.monotonic() + (40 if frozen else 6)
    while time.monotonic() < deadline:
        status = service_status()
        if same_workspace(status) and same_data_dir(status) and valid_pid(status.get('pid')):
            write_state(status['pid'])
            return status
        if child.poll() is not None:
            write_state(child.pid, 'failed')
            raise LaunchError(f'软件启动失败，请查看：{LOG_PATH}')
        time.sleep(0.12)
    raise LaunchError(f'软件仍在启动，请稍后重新双击启动文件。运行记录：{LOG_PATH}')


def launch(*, no_browser=False, restart=False):
    status = service_status()
    if same_workspace(status):
        if not same_data_dir(status):
            raise LaunchError('当前服务使用了另一个资料库。请关闭原服务后，再使用此文件夹启动。')
        if restart:
            stop_owned_service(status)
            status = None
        else:
            if valid_pid(status.get('pid')):
                write_state(status['pid'])
    elif port_in_use():
        raise LaunchError('本地端口 8765 已被其他服务占用，请先关闭占用服务，再启动本软件。')
    else:
        status = None
    if status is None:
        status = start_service()
    if not no_browser:
        webbrowser.open(URL)
    print(f'{SOFTWARE}已就绪：{URL}')
    return status


def main():
    parser = argparse.ArgumentParser(description='启动或重新打开 KCG 食品英文标签生成器')
    parser.add_argument('--no-browser', action='store_true', help='启动服务时不自动打开浏览器')
    parser.add_argument('--restart', action='store_true', help='安全重启此文件夹所属的软件服务')
    args = parser.parse_args()
    try:
        launch(no_browser=args.no_browser, restart=args.restart)
    except (LaunchError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
