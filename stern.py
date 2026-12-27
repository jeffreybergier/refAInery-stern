#!/usr/bin/python3 -I
"""Reconcile a single provisioned device against strongSwan VICI."""
import argparse
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
import tomllib


POLL_SECONDS = 3
GRACE_SECONDS = 5


def validate_name(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}', value):
        raise ValueError('invalid identifier')


@dataclass(frozen=True)
class Binding:
    connection: str
    login: str
    child: str
    reqid: int
    address: str
    network: str

    def __post_init__(self):
        for value in (self.connection, self.login, self.child):
            validate_name(value)
        if type(self.reqid) is not int or not 0 < self.reqid < 2**32:
            raise ValueError('invalid request ID')
        if str(IPv4Address(self.address)) != self.address or str(IPv4Network(self.network)) != self.network:
            raise ValueError('expected canonical IPv4 address and network')

    def classify(self, snapshot):
        """Only an installed child proves the data path. Reject competing claims."""
        address = self.address.encode()
        selector = address + b'/32'
        reqid = str(self.reqid).encode()
        matches = 0
        for record in snapshot:
            for name, ike in record.items():
                children = ike.get('child-sas', {}).values()
                vips = ike.get('remote-vips', [])
                if name != self.connection:
                    if address in vips or any(c.get('reqid') == reqid or
                                              selector in c.get('remote-ts', []) for c in children):
                        return 'conflict'
                    continue
                if ike.get('state') != b'ESTABLISHED':
                    continue
                if (ike.get('version') != b'1' or ike.get('remote-xauth-id') != self.login.encode()
                        or vips != [address]):
                    return 'conflict'
                installed = False
                for child in children:
                    if child.get('state') != b'INSTALLED':
                        continue
                    if (child.get('name') != self.child.encode() or child.get('reqid') != reqid
                            or child.get('mode') != b'TUNNEL' or child.get('protocol') != b'ESP'
                            or child.get('remote-ts') != [selector]
                            or child.get('local-ts') != [self.network.encode()]):
                        return 'conflict'
                    installed = True
                matches += int(installed)
        if matches > 1:
            return 'conflict'
        return 'ready' if matches else 'absent'


def systemctl(*args):
    return subprocess.run(['/usr/bin/systemctl', *args], check=True, timeout=40,
                          stdout=subprocess.PIPE, text=True).stdout.strip()


class Controller:
    def __init__(self, device, binding):
        validate_name(device)
        self.unit = f'stern@{device}.service'
        self.binding = binding
        self.seen_ready = False
        self.missing_since = None

    def action(self, snapshot, state, now):
        tunnel = self.binding.classify(snapshot)
        running = state in ('active', 'activating', 'reloading')
        if tunnel == 'ready':
            self.seen_ready = True
            self.missing_since = None
            return 'start' if state in ('inactive', 'failed') else None
        if tunnel == 'absent' and self.seen_ready and running:
            if self.missing_since is None:
                self.missing_since = now
            if now - self.missing_since < GRACE_SECONDS:
                return None
        self.seen_ready = False
        self.missing_since = None
        return 'stop' if running else None

    def reconcile(self, snapshot, readonly=False):
        state = systemctl('show', '-p', 'ActiveState', '--value', self.unit)
        if readonly:
            print(f'{self.unit} tunnel={self.binding.classify(snapshot)} service={state}')
            return
        action = self.action(snapshot, state, time.monotonic())
        if action:
            print(f'{action} {self.unit}', flush=True)
            systemctl(action, self.unit)


def connect():
    sock = socket.socket(socket.AF_UNIX)
    sock.connect('/run/charon.vici')
    return sock


def run(controller, readonly):
    import vici
    # Bound partial frames as well as stalled requests. On failure systemd's
    # ExecStopPost takes the node offline before restarting this controller.
    signal.alarm(60)
    with connect() as query:
        session = vici.Session(query)
        controller.reconcile(list(session.list_sas()), readonly)
        if readonly:
            return
        # Separate streams: events are wakeups, never authorization decisions.
        with connect() as events:
            for _ in vici.Session(events).listen(['child-updown', 'ike-updown', 'child-rekey'],
                                                  timeout=POLL_SECONDS):
                signal.alarm(60)
                controller.reconcile(list(session.list_sas()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['watch', 'status'])
    parser.add_argument('device')
    args = parser.parse_args()
    try:
        validate_name(args.device)
        with (Path('/etc/stern') / args.device / 'binding.toml').open('rb') as f:
            binding = Binding(**tomllib.load(f))
        run(Controller(args.device, binding), args.command == 'status')
    except Exception as error:
        print(f'STERN: check binding, VICI and service state ({type(error).__name__})', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.path.insert(0, '/usr/local/lib/stern/vici.whl')
    sys.exit(main())
