import ast
import threading
from collections import defaultdict

import db
from langgraph.checkpoint.memory import InMemorySaver

NAME = "approvals"


class SavedMemory(InMemorySaver):

    def __init__(self, name: str):
        super().__init__()
        self.name, self.lock = name, threading.RLock()
        text = db.get_text(name)
        if text:
            saved = ast.literal_eval(text)
            for thread, spaces in saved["storage"].items():
                for space, points in spaces.items():
                    self.storage[thread][space].update(points)
            self.writes.update(saved["writes"])
            self.blobs.update(saved["blobs"])

    def _save(self):
        plain = {
            "storage": {t: {s: dict(p) for s, p in spaces.items()} for t, spaces in self.storage.items()},
            "writes": {k: dict(v) for k, v in self.writes.items()},
            "blobs": dict(self.blobs),
        }
        db.set_text(self.name, repr(plain))

    def put(self, *args, **kwargs):
        with self.lock:
            result = super().put(*args, **kwargs)
            self._save()
            return result

    def put_writes(self, *args, **kwargs):
        with self.lock:
            super().put_writes(*args, **kwargs)
            self._save()

    def delete_thread(self, thread_id):
        with self.lock:
            super().delete_thread(thread_id)
            self._save()

    def get_tuple(self, config):
        with self.lock:
            return super().get_tuple(config)


_savers: dict[str, FileSaver] = {}
_lock = threading.Lock()


def saver() -> FileSaver:
    with _lock:
        if NAME not in _savers:
            _savers[NAME] = SavedMemory(NAME)
        return _savers[NAME]


def purge(keep: set) -> None:
    for thread in [t for t in list(saver().storage) if t not in keep]:
        saver().delete_thread(thread)
