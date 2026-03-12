import time
import random
from .hotkeys import ensure_not_stopped


def human_random(min_val: float, max_val: float) -> float:
    """以高斯分佈產生隨機值，模擬人類行為的自然變異。

    mean = 中點，sigma = range/6（3-sigma 規則，99.7% 自然落在範圍內）。
    結果 clamp 到 [min_val, max_val] 以防極端離群值。
    """
    if min_val >= max_val:
        return min_val
    mean = (min_val + max_val) / 2
    sigma = (max_val - min_val) / 6
    value = random.gauss(mean, sigma)
    return max(min_val, min(max_val, value))


def _sleep_with_poll(seconds: float, *, poll_interval: float = 0.05):
    """睡眠並以固定頻率輪詢停止鍵 (F12)。"""
    end = time.time() + seconds
    while True:
        ensure_not_stopped()
        remaining = end - time.time()
        if remaining <= 0:
            break
        time.sleep(min(poll_interval, remaining))


def random_sleep(min_s: float, max_s: float, *, poll_interval: float = 0.05):
    """在每次隨機睡眠期間輪詢 F12 以允許隨時停止。使用高斯分佈模擬人類節奏。"""
    total = human_random(min_s, max_s)
    _sleep_with_poll(total, poll_interval=poll_interval)


def sleep_quick(seconds: float, *, poll_interval: float = 0.05):
    """一般睡眠（非隨機），同樣支援 F12 停止輪詢。"""
    _sleep_with_poll(seconds, poll_interval=poll_interval)