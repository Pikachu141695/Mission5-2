"""정책 비교: 같은 명령을 LRU와 LFU에 똑같이 보내고, 남는 키와 적중률을 비교합니다."""

import random

from main import execute, tokenize
from store import Store

POLICIES = ["allkeys-lru", "allkeys-lfu"]


def new_store(policy: str, limit: int) -> Store:
    store = Store()
    execute(store, ["CONFIG", "SET", "maxmemory-policy", policy])
    execute(store, ["CONFIG", "SET", "maxmemory", str(limit)])
    return store


def check_same_keys() -> None:
    """키 세 개를 저장하고 조회한 뒤, 네 번째 키를 저장해 하나를 비우게 합니다."""
    lines = [
        "SET home 1", "SET news 1", "SET memo 1",
        "GET home", "GET home", "GET home", "GET news", "GET memo",
        "SET mail 1",
    ]
    print("[같은 키 묶음, 같은 명령] 상한 15 (한 쌍 5바이트, 세 쌍까지)")
    print(" / ".join(lines))
    for policy in POLICIES:
        store = new_store(policy, 15)
        for line in lines:
            execute(store, tokenize(line))
        kept: list[str] = []
        gone: list[str] = []
        for key in ["home", "news", "memo", "mail"]:
            alive = execute(store, ["EXISTS", key]) == "(integer) 1"
            (kept if alive else gone).append(key)
        print(f"{policy}: 비운 키 {' '.join(gone)} · 남은 키 {' '.join(kept)}")


def read(store: Store, key: str) -> bool:
    """캐시처럼 씁니다. 있으면 True(적중), 없으면 원본에서 가져왔다고 보고 저장합니다."""
    if execute(store, ["GET", key]) != "(nil)":
        return True
    execute(store, ["SET", key, "x" * (10 - len(key))])  # 한 쌍을 10바이트로 맞춥니다.
    return False


def check_one_time_reads() -> None:
    """인기 키 20개를 읽는 사이사이에, 한 번만 읽고 마는 키가 하나씩 끼어듭니다."""
    print("\n[한 번만 읽는 키가 섞일 때] 상한 25쌍, 인기 키 20개를 2000번 조회, 한 번만 읽는 키 2000개")
    for policy in POLICIES:
        rng = random.Random(1)
        store = new_store(policy, 250)
        hits = 0
        for i in range(2000):
            hits += read(store, f"p{rng.randrange(20)}")
            read(store, f"once{i}")
        print(f"{policy}: 인기 키 적중 {hits} / 2000")


def check_changing_popularity() -> None:
    """처음 2000번은 a 키들이, 그 뒤 2000번은 b 키들이 인기입니다."""
    print("\n[인기가 바뀔 때] 상한 25쌍, 인기 키가 a 20개에서 b 20개로 바뀐 뒤의 2000번")
    for policy in POLICIES:
        rng = random.Random(1)
        store = new_store(policy, 250)
        for _ in range(2000):
            read(store, f"a{rng.randrange(20)}")
        hits = 0
        for _ in range(2000):
            hits += read(store, f"b{rng.randrange(20)}")
        old = 0
        for i in range(20):
            old += execute(store, ["EXISTS", f"a{i}"]) == "(integer) 1"
        print(f"{policy}: b 키 적중 {hits} / 2000 · 더는 읽지 않는 a 키가 차지한 자리 {old}개")


if __name__ == "__main__":
    check_same_keys()
    check_one_time_reads()
    check_changing_popularity()
