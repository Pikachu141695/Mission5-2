"""경계 규칙 확인: 명령마다 만료된 키를 어떻게 다루고 사용 순서를 바꾸는지 실제로 봅니다."""

import time

from main import execute, tokenize
from store import Store

# 표의 명령 10가지. {key} 자리에 확인할 키 이름이 들어갑니다.
COMMANDS = [
    "SET {key} 9", "GET {key}", "DEL {key}", "EXISTS {key}", "DBSIZE", "KEYS",
    "EXPIRE {key} 60", "TTL {key}", "CONFIG SET maxmemory 100", "INFO memory",
]
WAIT = 1.1  # 1초 만료가 확실히 지나도록 기다리는 시간


def run(store: Store, *lines: str) -> str:
    """명령을 차례로 실행하고 마지막 출력만 한 줄로 돌려줍니다."""
    reply = ""
    for line in lines:
        reply = execute(store, tokenize(line))
    return reply.replace("\n", " ")


def eviction_order(store: Store) -> str:
    """상한을 1바이트씩 낮춰 모두 비우면서, 사라진 순서대로 키를 적습니다."""
    order: list[str] = []
    left = [name for name in ["a", "b", "c"] if exists(store, name)]
    for limit in range(6, 0, -1):  # 한 쌍이 2바이트이므로 6에서 시작합니다.
        run(store, f"CONFIG SET maxmemory {limit}")
        order += [name for name in left if not exists(store, name)]
        left = [name for name in left if exists(store, name)]
    return " ".join(order)


def exists(store: Store, name: str) -> bool:
    return run(store, f"EXISTS {name}") == "(integer) 1"


def check_table() -> None:
    # 만료 처리: 명령마다 저장소를 따로 만들어 1초 만료를 걸고, 한꺼번에 기다립니다.
    expired: list[Store] = []
    for _ in COMMANDS:
        store = Store()
        run(store, "SET k old", "EXPIRE k 1")
        expired.append(store)
    time.sleep(WAIT)

    print("명령 | 만료된 k에 실행한 결과 | a에 실행한 뒤 비워지는 순서 | 사용 순서 갱신")
    for command, store in zip(COMMANDS, expired):
        reply = run(store, command.format(key="k"))
        # 사용 순서: a, b, c 순서로 저장하고 a에 명령을 실행한 뒤, 비워지는 순서를 봅니다.
        fresh = Store()
        run(fresh, "SET a 1", "SET b 1", "SET c 1", command.format(key="a"))
        order = eviction_order(fresh)
        changed = "O" if order == "b c a" else "X"
        print(f"{command.format(key='키')} | {reply} | {order} | {changed}")


def check_stale() -> None:
    """만료를 건 뒤에 상황이 바뀌면 힙에 오래된 항목이 남습니다. 그 시각이 지나도 데이터가 남는지 봅니다."""
    cases = [
        ["SET k old", "EXPIRE k 1", "EXPIRE k 100"],
        ["SET k old", "EXPIRE k 1", "SET k new"],
        ["SET k old", "EXPIRE k 1", "DEL k", "SET k new"],
        ["CONFIG SET maxmemory 8", "SET k old", "EXPIRE k 1", "SET other 123", "SET k new"],
    ]
    stores: list[Store] = []
    sizes: list[int] = []
    for lines in cases:
        store = Store()
        run(store, *lines)
        stores.append(store)
        sizes.append(store.heap_size)
    time.sleep(WAIT)

    print(f"\n[오래된 만료 정보: 1초 만료를 건 뒤 바꾸고 {WAIT}초가 지났을 때]")
    for lines, store, size in zip(cases, stores, sizes):
        value, ttl = run(store, "GET k"), run(store, "TTL k")
        print(f"{' → '.join(lines)}")
        print(f"  GET k {value} · TTL k {ttl} · 힙 항목 {size}개 → {store.heap_size}개")


def check_heap_growth() -> None:
    """로그인 연장처럼 같은 키에 EXPIRE를 되풀이해도 힙이 계속 커지지 않는지 봅니다."""
    store = Store()
    run(store, "SET session user1")
    largest = 0
    for _ in range(10_000):
        run(store, "EXPIRE session 1800")
        largest = max(largest, store.heap_size)
    print("\n[같은 키에 EXPIRE 10000번]")
    print(f"힙 항목이 가장 많았을 때 {largest}개 · TTL session {run(store, 'TTL session')}")


def check_together() -> None:
    """만료와 비우기가 한 명령에서 겹치면 만료가 먼저인지 봅니다."""
    store = Store()
    run(store, "CONFIG SET maxmemory 6", "SET a 1", "SET b 1", "SET c 1", "EXPIRE c 1")
    time.sleep(WAIT)
    run(store, "SET d 1")
    print("\n[상한 6에 a, b, c가 가득 찬 상태에서 c만 만료된 뒤 SET d 1]")
    print(f"KEYS {run(store, 'KEYS')}")
    print(f"INFO memory {run(store, 'INFO memory')}")


if __name__ == "__main__":
    check_table()
    check_stale()
    check_heap_growth()
    check_together()
