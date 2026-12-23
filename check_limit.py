"""상한 확인: 상한을 넘게 저장하면서 사용량, 사라진 키 수, evicted_keys를 맞춰 봅니다.

사용자가 입력하는 명령(SET, GET, KEYS, INFO memory)의 출력만 보고 셉니다.
"""

import random

from main import execute, tokenize
from store import Store


def memory(store: Store) -> tuple[int, int]:
    """INFO memory에서 used_memory와 evicted_keys를 읽습니다."""
    lines = execute(store, ["INFO", "memory"]).split("\n")
    return int(lines[0].split(":")[1]), int(lines[2].split(":")[1])


def alive_keys(store: Store) -> list[str]:
    """KEYS에서 키 이름만 읽습니다."""
    if execute(store, ["DBSIZE"]) == "(integer) 0":
        return []
    return [line.split('"')[1] for line in execute(store, ["KEYS"]).split("\n")]


def check_small() -> None:
    """상한 20바이트에 여섯 쌍을 저장합니다."""
    limit = 20
    pairs = ["color red", "fruit apple", "city seoul", "note memo", "day mon", "id 42"]
    store = Store()
    execute(store, ["CONFIG", "SET", "maxmemory", str(limit)])

    # 저장할 때마다 바로 전과 비교해 어떤 키가 사라졌는지 적어 둡니다.
    details: list[str] = []
    before: list[str] = []
    for pair in pairs:
        reply = execute(store, tokenize(f"SET {pair}"))
        after = alive_keys(store)
        lost = [key for key in before if execute(store, ["EXISTS", key]) == "(integer) 0"]
        details.append(
            f"SET {pair} -> {reply} · {len(pair) - 1}바이트 · "
            f"비운 키: {' '.join(lost) or '없음'} · 사용량 {memory(store)[0]}"
        )
        before = after

    used, evicted = memory(store)
    missing = 0
    for pair in pairs:
        if execute(store, ["EXISTS", pair.split()[0]]) == "(integer) 0":
            missing += 1
    print(f"상한 {limit}")
    print(f"저장 시도 {len(pairs)}건")
    print(f"비운 키 {missing}건")
    print(f"제거 수 {evicted}")
    print(f"확인 시점 사용량 {used} ({'상한 이하' if used <= limit else '상한 초과'})")

    print("\n[저장할 때마다]")
    print("\n".join(details))
    print("\n[저장한 키를 모두 조회]")
    for pair in pairs:
        key = pair.split()[0]
        print(f"GET {key} -> {execute(store, ['GET', key])}")


def check_random() -> None:
    """무작위로 10,000번 저장하면서 매번 사용량과 사라진 키를 직접 셉니다."""
    limit, names, rounds = 1000, 500, 10_000
    rng = random.Random(52)
    store = Store()
    execute(store, ["CONFIG", "SET", "maxmemory", str(limit)])

    values = [""] * names  # 키마다 마지막으로 저장에 성공한 값
    alive = [False] * names
    over = largest = different = refused = lost = 0
    for _ in range(rounds):
        execute(store, ["GET", f"k{rng.randrange(names)}"])  # 조회를 섞어 사용 순서를 바꿉니다.
        number = rng.randrange(names)
        value = "값" * rng.randrange(1, 40) if rng.random() < 0.99 else "x" * 1000
        if execute(store, ["SET", f"k{number}", value]) == "OK":
            values[number] = value
        else:
            refused += 1

        # 1) 사용량: 남아 있는 키와 값의 바이트를 직접 더해 INFO와 비교합니다.
        now_alive = [False] * names
        total = 0
        for key in alive_keys(store):
            index = int(key[1:])
            now_alive[index] = True
            total += len(key.encode()) + len(values[index].encode())
        used, evicted = memory(store)
        over += used > limit
        different += used != total
        largest = max(largest, used)
        # 2) 사라진 키: 바로 전에는 있었는데 지금 없는 키를 셉니다.
        for index in range(names):
            lost += alive[index] and not now_alive[index]
        alive = now_alive

    print(f"\n[무작위 저장 {rounds}번, 키 {names}가지, 상한 {limit}]")
    print(f"상한보다 커서 거절된 저장(OOM) {refused}번")
    print(f"사용량이 상한을 넘은 횟수 {over}번, 가장 컸던 사용량 {largest}")
    print(f"INFO의 사용량과 직접 더한 값이 달랐던 횟수 {different}번")
    print(f"사라진 키를 직접 센 수 {lost}")
    print(f"evicted_keys {evicted}")


if __name__ == "__main__":
    check_small()
    check_random()
