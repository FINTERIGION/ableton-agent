"""Ableton Live 12 ControlSurface with 100% main-thread time-sliced command execution."""

import collections
import math
import os
import queue
import threading
import time
import traceback

try:
    from ableton.v2.control_surface import ControlSurface as _BaseControlSurface

    _FRAMEWORK_NAME = "ableton.v2"
except Exception:  # pragma: no cover - fallback for older Live builds
    from _Framework.ControlSurface import ControlSurface as _BaseControlSurface

    _FRAMEWORK_NAME = "_Framework"

from . import PROTOCOL_VERSION, SCRIPT_VERSION
from .handlers import CommandError, DeferredResponse, dispatch_command
from .handlers.mixer import VolumeMapper
from .server import DEFAULT_PORT, FramedTcpServer

MAIN_THREAD_BUDGET_SEC = 0.008  # 8ms soft budget per Live tick


class _PendingTask:
    __slots__ = ("request", "reply_queue", "deadline")

    def __init__(self, request, reply_queue, deadline):
        self.request = request
        self.reply_queue = reply_queue
        self.deadline = deadline


class AbletonAgentControlSurface(_BaseControlSurface):
    """Main-thread safe Control Surface hosting the AbletonAgent TCP bridge."""

    def __init__(self, c_instance):
        super().__init__(c_instance)
        self._framework_name = _FRAMEWORK_NAME
        self._state_revision = 1
        self._rev_lock = threading.Lock()
        self._interactive_queue = queue.Queue()
        self._background_queue = queue.Queue()
        self._schedule_lock = threading.Lock()
        self._drain_scheduled = False
        self._disconnected = False

        # Runtime caches owned strictly by the Live main thread
        self.browser_uri_cache = collections.OrderedDict()
        self.browser_scan_sessions = {}
        self.volume_mapper = VolumeMapper()
        self._listeners_attached = False

        raw_port = os.environ.get("ABLETON_PORT") or os.environ.get("ABLETON_AGENT_PORT") or str(DEFAULT_PORT)
        try:
            port = int(raw_port)
        except ValueError:
            port = DEFAULT_PORT
        auth_token = (os.environ.get("ABLETON_AGENT_TOKEN") or "").strip() or None
        self._server = FramedTcpServer(
            dispatch_fn=self._enqueue_and_wait,
            log_fn=self.log_info,
            port=port,
            auth_token=auth_token,
        )
        self._attach_state_listeners()
        try:
            self._server.start()
        except Exception:
            self.log_info("Failed to start AbletonAgent TCP server:\n" + traceback.format_exc())

    # ------------------------------------------------------------------
    # Live API accessors (uniform across ableton.v2 and _Framework)
    # ------------------------------------------------------------------

    def get_song(self):
        song_attr = self.song
        return song_attr() if callable(song_attr) else song_attr

    def get_application(self):
        app_attr = self.application
        return app_attr() if callable(app_attr) else app_attr

    def log_info(self, message):
        try:
            self.log_message("[AbletonAgent] " + str(message))
        except Exception:
            pass

    @property
    def framework_name(self):
        return self._framework_name

    @property
    def script_version(self):
        return SCRIPT_VERSION

    @property
    def protocol_version(self):
        return PROTOCOL_VERSION

    @property
    def state_revision(self):
        with self._rev_lock:
            return self._state_revision

    def bump_revision(self):
        with self._rev_lock:
            self._state_revision += 1
            return self._state_revision

    # ------------------------------------------------------------------
    # Lightweight passive LOM state listeners
    # ------------------------------------------------------------------

    def _on_song_changed(self):
        self.bump_revision()

    def _attach_state_listeners(self):
        if self._listeners_attached:
            return
        try:
            song = self.get_song()
            for attr in (
                "add_tracks_listener",
                "add_return_tracks_listener",
                "add_cue_points_listener",
                "add_tempo_listener",
            ):
                fn = getattr(song, attr, None)
                if callable(fn):
                    try:
                        fn(self._on_song_changed)
                    except Exception:
                        pass
            self._listeners_attached = True
        except Exception:
            self.log_info("Could not attach state listeners:\n" + traceback.format_exc())

    def _detach_state_listeners(self):
        if not self._listeners_attached:
            return
        try:
            song = self.get_song()
            for attr in (
                "remove_tracks_listener",
                "remove_return_tracks_listener",
                "remove_cue_points_listener",
                "remove_tempo_listener",
            ):
                fn = getattr(song, attr, None)
                if callable(fn):
                    try:
                        fn(self._on_song_changed)
                    except Exception:
                        pass
        except Exception:
            pass
        self._listeners_attached = False

    # ------------------------------------------------------------------
    # Thread-safe dispatch from socket thread -> Live main thread
    # ------------------------------------------------------------------

    def _enqueue_and_wait(self, request):
        req_id = request.get("id")
        if self._disconnected:
            return {
                "id": req_id,
                "ok": False,
                "state_revision": self.state_revision,
                "error": {
                    "code": "ERR_CONNECTION",
                    "message": "AbletonAgent Control Surface is shutting down.",
                    "details": {},
                },
            }

        try:
            raw_timeout = request.get("timeout_sec")
            timeout_sec = 15.0 if raw_timeout is None else float(raw_timeout)
            if not math.isfinite(timeout_sec) or timeout_sec <= 0.0:
                timeout_sec = 15.0
            else:
                timeout_sec = max(0.1, min(300.0, timeout_sec))
        except (TypeError, ValueError):
            timeout_sec = 15.0
        priority = request.get("priority", "interactive")
        reply_queue = queue.Queue(maxsize=1)
        task = _PendingTask(request, reply_queue, time.monotonic() + timeout_sec)

        if priority == "background":
            self._background_queue.put(task)
        else:
            self._interactive_queue.put(task)

        self._request_drain()

        try:
            return reply_queue.get(timeout=timeout_sec)
        except queue.Empty:
            return {
                "id": req_id,
                "ok": False,
                "state_revision": self.state_revision,
                "error": {
                    "code": "ERR_TIMEOUT",
                    "message": "Command '%s' timed out after %.1fs on Live main thread."
                    % (request.get("command"), timeout_sec),
                    "details": {"command": request.get("command"), "timeout_sec": timeout_sec},
                },
            }

    def _request_drain(self):
        with self._schedule_lock:
            if self._drain_scheduled or self._disconnected:
                return
            self._drain_scheduled = True
        try:
            self.schedule_message(0, self._drain_queue)
        except Exception:
            with self._schedule_lock:
                self._drain_scheduled = False

    def _pop_next_task(self):
        try:
            return self._interactive_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            return self._background_queue.get_nowait()
        except queue.Empty:
            return None

    def _has_pending_tasks(self):
        return (not self._interactive_queue.empty()) or (not self._background_queue.empty())

    def _drain_queue(self):
        with self._schedule_lock:
            self._drain_scheduled = False
        if self._disconnected:
            return

        tick_start = time.monotonic()
        executed = 0

        while True:
            task = self._pop_next_task()
            if task is None:
                break

            if time.monotonic() > task.deadline:
                continue

            self._execute_task_on_main_thread(task)

            executed += 1
            if (time.monotonic() - tick_start) >= MAIN_THREAD_BUDGET_SEC:
                break

        if self._has_pending_tasks() and not self._disconnected:
            self._request_drain()

    def _format_ok_response(self, req_id, result):
        return {
            "id": req_id,
            "ok": True,
            "state_revision": self.state_revision,
            "result": result,
            "error": None,
        }

    def _format_error_response(self, req_id, command, exc):
        if isinstance(exc, CommandError):
            return {
                "id": req_id,
                "ok": False,
                "state_revision": self.state_revision,
                "result": None,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
            }
        tb = traceback.format_exc()
        self.log_info("Unhandled error in command '%s':\n%s" % (command, tb))
        return {
            "id": req_id,
            "ok": False,
            "state_revision": self.state_revision,
            "result": None,
            "error": {
                "code": "ERR_INTERNAL",
                "message": str(exc),
                "details": {"command": command, "type": type(exc).__name__},
            },
        }

    def _execute_task_on_main_thread(self, task):
        request = task.request
        req_id = request.get("id")
        command = request.get("command")
        params = request.get("params") or {}

        def _deliver(payload):
            try:
                task.reply_queue.put_nowait(payload)
            except queue.Full:
                pass

        try:
            result = dispatch_command(self, command, params)
            if isinstance(result, DeferredResponse):
                settled = {"done": False}

                def _resolve(final_result):
                    if settled["done"]:
                        return
                    settled["done"] = True
                    _deliver(self._format_ok_response(req_id, final_result))

                def _reject(exc):
                    if settled["done"]:
                        return
                    settled["done"] = True
                    _deliver(self._format_error_response(req_id, command, exc))

                try:
                    result.starter_fn(_resolve, _reject)
                except Exception as exc:
                    _reject(exc)
                return

            _deliver(self._format_ok_response(req_id, result))
        except Exception as exc:
            _deliver(self._format_error_response(req_id, command, exc))

    def disconnect(self):
        self._disconnected = True
        self._detach_state_listeners()
        # Immediately wake any client threads blocked on pending tasks
        while True:
            task = self._pop_next_task()
            if task is None:
                break
            try:
                task.reply_queue.put_nowait(
                    {
                        "id": task.request.get("id"),
                        "ok": False,
                        "state_revision": self.state_revision,
                        "error": {
                            "code": "ERR_CONNECTION",
                            "message": "AbletonAgent Control Surface is shutting down.",
                            "details": {},
                        },
                    }
                )
            except queue.Full:
                pass
        try:
            self._server.stop()
        except Exception:
            pass
        super().disconnect()
