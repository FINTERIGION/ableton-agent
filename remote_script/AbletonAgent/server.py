"""Localhost-only framed TCP server running in daemon threads inside Ableton Live."""

import hmac
import os
import socket
import threading
import traceback

from .framing import FramingError, recv_frame, send_frame

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9877
MAX_CONCURRENT_CLIENTS = 8


class FramedTcpServer:
    """Listens on 127.0.0.1 and delegates every command to the main-thread dispatcher."""

    def __init__(
        self,
        dispatch_fn,
        log_fn,
        host=DEFAULT_HOST,
        port=DEFAULT_PORT,
        auth_token=None,
        max_clients=MAX_CONCURRENT_CLIENTS,
    ):
        self._dispatch_fn = dispatch_fn
        self._log = log_fn
        self._host = host
        self._port = port
        self._auth_token = (str(auth_token).strip() if auth_token else "") or None
        self._max_clients = max(1, int(max_clients))
        self._stop_event = threading.Event()
        self._server_sock = None
        self._accept_thread = None
        self._clients_lock = threading.Lock()
        self._client_socks = set()

    @property
    def port(self):
        return self._port

    def start(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if excl is not None:
                try:
                    sock.setsockopt(socket.SOL_SOCKET, excl, 1)
                except OSError:
                    pass
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self._host, self._port))
        sock.listen(8)
        sock.settimeout(0.5)
        self._server_sock = sock
        self._stop_event.clear()
        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="AbletonAgentAccept",
            daemon=True,
        )
        self._accept_thread.start()
        self._log("AbletonAgent TCP server listening on %s:%d" % (self._host, self._port))

    def stop(self):
        self._stop_event.set()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None
        with self._clients_lock:
            socks = list(self._client_socks)
            self._client_socks.clear()
        for csock in socks:
            try:
                csock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                csock.close()
            except OSError:
                pass
        if self._accept_thread is not None and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=1.5)
        self._log("AbletonAgent TCP server stopped.")

    def _accept_loop(self):
        while not self._stop_event.is_set():
            sock = self._server_sock
            if sock is None:
                break
            try:
                client_sock, addr = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                if not self._stop_event.is_set():
                    self._log("AbletonAgent accept error:\n" + traceback.format_exc())
                break
            try:
                client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                client_sock.settimeout(5.0)
            except OSError:
                pass
            with self._clients_lock:
                if len(self._client_socks) >= self._max_clients:
                    rejected = True
                else:
                    self._client_socks.add(client_sock)
                    rejected = False
            if rejected:
                try:
                    send_frame(
                        client_sock,
                        {
                            "id": None,
                            "ok": False,
                            "error": {
                                "code": "ERR_BUSY",
                                "message": "Too many concurrent TCP clients (max %d)." % self._max_clients,
                                "details": {"max_clients": self._max_clients},
                            },
                        },
                    )
                except OSError:
                    pass
                try:
                    client_sock.close()
                except OSError:
                    pass
                continue
            thread = threading.Thread(
                target=self._handle_client,
                args=(client_sock, addr),
                name="AbletonAgentClient-%s" % addr[1],
                daemon=True,
            )
            thread.start()

    def _handle_client(self, client_sock, addr):
        try:
            while not self._stop_event.is_set():
                try:
                    request = recv_frame(client_sock)
                except TimeoutError:
                    continue
                except EOFError:
                    break
                except FramingError as exc:
                    try:
                        send_frame(
                            client_sock,
                            {
                                "id": None,
                                "ok": False,
                                "error": {"code": "ERR_PROTOCOL", "message": str(exc), "details": {}},
                            },
                        )
                    except OSError:
                        pass
                    break
                except OSError:
                    break

                if self._auth_token is not None:
                    provided = str(request.get("token") or "")
                    if not hmac.compare_digest(provided, self._auth_token):
                        try:
                            send_frame(
                                client_sock,
                                {
                                    "id": request.get("id"),
                                    "ok": False,
                                    "error": {
                                        "code": "ERR_PROTOCOL",
                                        "message": "Invalid or missing ABLETON_AGENT_TOKEN.",
                                        "details": {},
                                    },
                                },
                            )
                        except OSError:
                            pass
                        break

                response = self._dispatch_fn(request)
                try:
                    send_frame(client_sock, response)
                except OSError:
                    break
        except Exception:
            self._log(
                "AbletonAgent client handler error (%s):\n%s" % (addr, traceback.format_exc())
            )
        finally:
            with self._clients_lock:
                self._client_socks.discard(client_sock)
            try:
                client_sock.close()
            except OSError:
                pass
