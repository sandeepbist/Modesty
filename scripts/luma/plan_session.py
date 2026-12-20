import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import threading


def selection():
    state = Path(os.getenv("XDG_STATE_HOME") or Path.home()/".local/state")
    try:
        data = (state/"modesty/codex-cli.json").read_bytes()
    except FileNotFoundError:
        return "default"
    config = json.loads(data)
    if not isinstance(config,dict) or not isinstance(config.get("directory"),str):
        raise ValueError("Invalid account selection.")
    home = Path(config["directory"])
    if not home.is_absolute() or not home.is_dir():
        raise ValueError("Selected account unavailable.")
    return hashlib.sha256(data).hexdigest()


def address(token):
    if not isinstance(token,str) or not re.fullmatch("[0-9a-f]{48}",token):
        raise ValueError("Invalid planner session.")
    return "\0modesty-luma-"+hashlib.sha256(token.encode()).hexdigest()


def receive(sock):
    with sock.makefile("rb") as stream:
        line = stream.readline(1_000_000)
    if not line.endswith(b"\n"):
        raise ValueError("Planner connection ended.")
    obj = json.loads(line)
    if not isinstance(obj,dict):
        raise ValueError("Invalid planner message.")
    return obj


def send(sock, obj):
    sock.sendall(json.dumps(obj).encode()+b"\n")


def request(token,prompt,schema):
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(36)
            client.connect(address(token))
            send(client,dict(token=token,prompt=prompt,schema=schema))
            reply = receive(client)
    except (OSError,ValueError):
        raise ValueError("Planner disconnected. Restart listening.") from None
    if not isinstance(reply.get("plan"),dict):
        raise ValueError(reply.get("error") or "Invalid plan.")
    return reply["plan"]


class Session:
    def __init__(self):
        self.token = secrets.token_hex(24)
        self.stop = threading.Event()
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(address(self.token))
        self.sock.listen(1)
        self.sock.settimeout(.2)
        self.worker = threading.Thread(target=self.serve,daemon=False)

    def start(self, *, warm=False):
        self.warm = warm
        self.worker.start()

    def close(self):
        self.stop.set()
        self.sock.close()
        self.worker.join()

    def serve(self):
        from .codex_server import Server

        server = bound = None
        try:
            if self.warm and not self.stop.is_set():
                try:
                    bound = selection()
                    server = Server(account=bound,cancelled=self.stop.is_set)
                except (OSError,ValueError,RuntimeError):
                    pass
            while not self.stop.is_set():
                try:
                    client,_ = self.sock.accept()
                except TimeoutError:
                    continue
                except OSError:
                    return
                with client:
                    client.settimeout(2)
                    def cancelled():
                        return self.stop.is_set() or bool(select.select([client],[],[],0)[0]) or selection()!=account
                    try:
                        message = receive(client)
                        if message.get("token") != self.token:
                            continue
                        account = selection()
                        if server is None or account!=bound:
                            if server:
                                server.close()
                                server = None
                            bound = account
                            server = Server(account=account,cancelled=cancelled)
                        if cancelled():
                            raise ValueError("Planner selection changed.")
                        plan = server.request(message["prompt"],message["schema"],cancelled)
                        if cancelled():
                            raise ValueError("Planner selection changed. Please repeat.")
                        send(client,dict(plan=plan))
                    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
                        if server:
                            server.close()
                            server = None
                        reason = "Codex unavailable. Check the selected account."
                        if "limit reached" in str(error).lower():
                            reason = "Codex limit reached. Switch accounts."
                        try:
                            send(client,dict(error=reason))
                        except OSError:
                            pass
        finally:
            if server:
                server.close()
