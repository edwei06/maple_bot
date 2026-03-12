"""Thread-safe stdout 重定向：將 print() 輸出導入 queue.Queue 供 GUI 消費。"""

import io
import queue


class StdoutRedirector(io.TextIOBase):
    """取代 sys.stdout，將所有 write() 放入 Queue。

    同時保留原始 stdout 供 debug 用途（可選）。
    """

    def __init__(self, log_queue: queue.Queue, original_stdout=None):
        self._queue = log_queue
        self._original = original_stdout

    def write(self, text: str) -> int:
        if text:
            self._queue.put(text)
            if self._original:
                try:
                    self._original.write(text)
                    self._original.flush()
                except Exception:
                    pass
        return len(text) if text else 0

    def flush(self):
        if self._original:
            try:
                self._original.flush()
            except Exception:
                pass

    def fileno(self):
        if self._original:
            return self._original.fileno()
        raise io.UnsupportedOperation("fileno")
