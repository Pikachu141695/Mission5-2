"""규모 확인: 키가 1,000개에서 100만 개로 늘 때 명령 하나의 시간이 어떻게 변하는지 잽니다.

100만 개까지 저장하므로 1~2분쯤 걸리고 메모리를 2GB 가까이 씁니다.
"""

import gc
import random
import time
import tracemalloc
from typing import Callable

from linked_list import LinkedList
from main import execute
from store import Store

SIZES = [1_000, 10_000, 100_000, 1_000_000]
SAMPLES = 20_000  # 평균을 낼 때 명령을 부르는 횟수
VALUE = "1234567890"


class SkipClock:
    """기다리지 않고 만료 시각을 넘기려고 쓰는 시계입니다."""

    now = 1000.0

    def __call__(self) -> float:
        return self.now


def key_name(number: int) -> str:
    return f"key{number:07}"  # 10바이트. 값까지 한 쌍이 20바이트입니다.


def average(action: Callable[[str], object], keys: list[str]) -> float:
    """키마다 action을 한 번씩 부르고, 한 번의 평균 시간을 마이크로초(백만분의 1초)로 돌려줍니다."""
    start = time.perf_counter()
    for key in keys:
        action(key)
    return (time.perf_counter() - start) / len(keys) * 1_000_000


def longest(action: Callable[[str], object], keys: list[str]) -> str:
    """키마다 action을 한 번씩 부르고, 전체 시간과 가장 오래 걸린 한 번을 적습니다."""
    worst, where = 0.0, 0
    start = before = time.perf_counter()
    for number, key in enumerate(keys, start=1):
        action(key)
        after = time.perf_counter()
        if after - before > worst:
            worst, where = after - before, number
        before = after
    return f"전체 {before - start:.2f}초, 가장 오래 걸린 한 번 {worst * 1000:.1f}ms ({where:,}번째)"


def compare_with_list(size: int) -> tuple[float, float]:
    """비교용: 해시 맵과 힙 없이 연결 리스트 하나만 있을 때의 시간입니다."""
    items = LinkedList()
    for number in range(size):
        items.insert_back(key_name(number))

    def find_and_move(key: str) -> None:
        for node in items.iter_nodes():
            if node.value == key:
                items.move_to_front(node)
                return

    def look_at_all(_: str) -> None:
        for _value in items.iter_forward():
            pass

    rng = random.Random(2)
    targets = [key_name(rng.randrange(size)) for _ in range(20)]
    return average(find_and_move, targets), average(look_at_all, targets)


def measure(size: int) -> str:
    """키 size개로 잰 평균은 표의 한 줄로 출력하고, 오래 걸린 순간들은 돌려줍니다."""
    clock = SkipClock()
    store = Store(clock)
    keys = [key_name(number) for number in range(size)]
    notes = ["SET: " + longest(lambda key: execute(store, ["SET", key, VALUE]), keys)]

    rng = random.Random(1)
    some = [rng.choice(keys) for _ in range(SAMPLES)]
    get = average(lambda key: execute(store, ["GET", key]), some)

    # 상한을 지금 사용량에 맞춰, 새 키를 저장할 때마다 하나씩 비우게 합니다.
    execute(store, ["CONFIG", "SET", "maxmemory", str(store.used_memory)])
    fresh = [f"new{number:07}" for number in range(SAMPLES)]
    evict = average(lambda key: execute(store, ["SET", key, VALUE]), fresh)
    assert store.evicted_keys == SAMPLES

    # 모든 키에 만료를 걸고, 아직 만료된 키가 없을 때 힙의 맨 위를 확인하는 시간을 잽니다.
    keys = store.keys()
    notes.append("EXPIRE: " + longest(lambda key: execute(store, ["EXPIRE", key, "1000"]), keys))
    check = average(lambda _: store.remove_expired(), some)
    notes.append("EXPIRE 다시 걸기: " + longest(lambda key: execute(store, ["EXPIRE", key, "2000"]), keys))

    clock.now += 5000  # 모두 만료된 뒤의 첫 명령
    notes.append(f"{len(store):,}개가 모두 만료된 뒤 첫 DBSIZE: " + longest(lambda _: execute(store, ["DBSIZE"]), [""]))
    assert len(store) == 0

    find, look = compare_with_list(size)
    print(f"{size:,} | {get:.1f} | {find:,.1f} | {evict:.1f} | {check:.2f} | {look:,.1f}", flush=True)
    return f"키 {size:,}개\n  " + "\n  ".join(notes)


def measure_memory(size: int) -> str:
    """used_memory와 파이썬이 실제로 잡은 메모리를 비교합니다."""
    tracemalloc.start()
    store = Store()
    for number in range(size):
        execute(store, ["SET", key_name(number), VALUE])
    actual = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    used = store.used_memory
    return f"키 {size:,}개: used_memory {used:,}바이트, 실제로 쓴 메모리 {actual:,}바이트 ({actual / used:.0f}배)"


def main() -> None:
    gc.disable()  # 파이썬의 메모리 청소가 끼어들면 시간이 들쭉날쭉해지므로 재는 동안 끕니다.
    print("한 번의 평균 시간(마이크로초)")
    print("키 수 | GET | 비교: 리스트를 훑어 찾기 | 하나 비우고 SET | 만료 확인(힙 맨 위) | 비교: 모든 키 훑기")
    details = [measure(size) for size in SIZES]
    print("\n" + "\n".join(details))
    print("\n" + measure_memory(100_000))


if __name__ == "__main__":
    main()
