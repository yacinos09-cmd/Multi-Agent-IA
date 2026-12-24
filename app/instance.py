"""Une instance par session Windows. Le second lancement envoie un signal sans secret."""
import ctypes
import os
import time
from ctypes import wintypes as wt

MUTEX = r"Local\StudioMultiAgentIA"  # Compatible avec le verrou 1.2.1
EVENT = r"Local\StudioMultiAgentIA.Open.V2"
EXISTS = 183
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258


class Instance:
    def __init__(self):
        self.mutex = None
        self.event = None
        if os.name != "nt":
            return
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, result, args in (
            ("CreateMutexW", wt.HANDLE, [wt.LPVOID, wt.BOOL, wt.LPCWSTR]),
            ("CreateEventW", wt.HANDLE, [wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR]),
            ("OpenEventW", wt.HANDLE, [wt.DWORD, wt.BOOL, wt.LPCWSTR]),
            ("SetEvent", wt.BOOL, [wt.HANDLE]),
            ("CloseHandle", wt.BOOL, [wt.HANDLE]),
            ("WaitForSingleObject", wt.DWORD, [wt.HANDLE, wt.DWORD]),
        ):
            fn = getattr(self.api, name)
            fn.restype = result
            fn.argtypes = args

    def start(self, background: bool) -> bool:
        if os.name != "nt":
            return True
        deadline = time.monotonic() + 6
        while True:
            ctypes.set_last_error(0)
            handle = self.api.CreateMutexW(None, False, MUTEX)
            err = ctypes.get_last_error()
            if not handle:
                raise ctypes.WinError(err)
            if err != EXISTS:
                self.mutex = handle
                # L'événement reste signalé même si le serveur est en cours de démarrage.
                self.event = self.api.CreateEventW(None, False, False, EVENT)
                if not self.event:
                    raise ctypes.WinError(ctypes.get_last_error())
                return True
            self.api.CloseHandle(handle)
            if background:
                return False
            signal = self.api.OpenEventW(2, False, EVENT)  # EVENT_MODIFY_STATE
            if signal:
                try:
                    if not self.api.SetEvent(signal):
                        raise ctypes.WinError(ctypes.get_last_error())
                    return False
                finally:
                    self.api.CloseHandle(signal)
            if time.monotonic() >= deadline:
                ctypes.windll.user32.MessageBoxW(
                    None,
                    "Une autre version de Studio IA est déjà lancée. "
                    "Utilisez « Arrêter le serveur » dans sa console. Si elle est inaccessible, "
                    "désactivez Studio IA dans les applications de démarrage, redémarrez Windows "
                    "et ouvrez le raccourci de cette installation.",
                    "Studio IA — instance active", 48,
                )
                return False
            time.sleep(0.1)

    def requested(self) -> bool:
        if not self.event:
            return False
        result = self.api.WaitForSingleObject(self.event, 0)
        if result not in (WAIT_TIMEOUT, WAIT_OBJECT_0):
            raise ctypes.WinError(ctypes.get_last_error())
        return result == WAIT_OBJECT_0

    def close(self) -> None:
        for h in (self.event, self.mutex):
            if h:
                self.api.CloseHandle(h)
        self.event = self.mutex = None
