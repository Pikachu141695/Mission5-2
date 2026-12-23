"""무작위 명령을 느리지만 단순한 모델과 비교합니다.

모델은 리스트 하나를 처음부터 끝까지 훑어 요구사항을 그대로 옮긴 것입니다.
빠른 구현(Store)과 모델의 출력이 한 번이라도 다르면 실패합니다.
"""

import random
import unittest

from tests.helpers import Session

KEYS = ["a", "b", "c", "dd", "키", "이름", "k1", "k2", "k3", "k4", "k5", "k6", "k7", "k8", "k9", "😀"]
VALUES = ["1", "22", "값", "4444", "서울시", "xxxxxxxxxxxx", "y" * 30]


class Row:
    def __init__(self, key: str, value: str, uses: int) -> None:
        self.key, self.value, self.uses = key, value, uses
        self.expires_at: int | None = None

    def size(self) -> int:
        return len(self.key.encode()) + len(self.value.encode())


class Model:
    """rows는 오래 쓰지 않은 것부터 최근에 쓴 것까지의 순서입니다."""

    def __init__(self) -> None:
        self.rows: list[Row] = []
        self.limit = 0
        self.evicted = 0
        self.lfu = False

    def used(self) -> int:
        return sum(row.size() for row in self.rows)

    def find(self, key: str) -> Row | None:
        for row in self.rows:
            if row.key == key:
                return row
        return None

    def drop(self, target: Row) -> None:
        self.rows = [row for row in self.rows if row is not target]

    def expire_rows(self, now: int) -> None:
        self.rows = [row for row in self.rows if row.expires_at is None or row.expires_at > now]

    def shrink(self, keep: Row | None) -> None:
        while self.limit != 0 and self.used() > self.limit:
            best = None
            for row in self.rows:  # 앞쪽이 오래된 것이므로 횟수가 같으면 먼저 본 것이 이깁니다.
                if row is not keep and (best is None or (self.lfu and row.uses < best.uses)):
                    best = row
            assert best is not None
            self.drop(best)
            self.evicted += 1

    def run(self, words: list[str], now: int) -> str:
        self.expire_rows(now)
        name, args = words[0], words[1:]
        row = self.find(args[0]) if len(args) > 0 else None
        if name == "SET":
            new = Row(args[0], args[1], min((row.uses if row else 0) + 1, 255))
            if self.limit != 0 and new.size() > self.limit:
                return "(error) OOM command not allowed when used_memory > 'maxmemory'"
            if row is not None:
                self.drop(row)
            self.rows.append(new)
            self.shrink(new)
            return "OK"
        if name == "GET":
            if row is None:
                return "(nil)"
            row.uses = min(row.uses + 1, 255)
            self.drop(row)
            self.rows.append(row)
            return f'"{row.value}"'
        if name == "DEL":
            if row is None:
                return "(integer) 0"
            self.drop(row)
            return "(integer) 1"
        if name == "EXISTS":
            return f"(integer) {int(row is not None)}"
        if name == "DBSIZE":
            return f"(integer) {len(self.rows)}"
        if name == "EXPIRE":
            if row is None:
                return "(integer) 0"
            if int(args[1]) <= 0:
                self.drop(row)
            else:
                row.expires_at = now + int(args[1]) * 1000
            return "(integer) 1"
        if name == "TTL":
            if row is None:
                return "(integer) -2"
            if row.expires_at is None:
                return "(integer) -1"
            return f"(integer) {-((now - row.expires_at) // 1000)}"
        if name == "INFO":
            return f"used_memory:{self.used()}\nmaxmemory:{self.limit}\nevicted_keys:{self.evicted}"
        assert name == "CONFIG"
        self.limit = int(words[3])
        self.shrink(None)
        return "OK"


class RandomTest(unittest.TestCase):
    def compare(self, seed: int, steps: int, lfu: bool) -> None:
        rng = random.Random(seed)
        session, model = Session(), Model()
        if lfu:
            session.do("CONFIG SET maxmemory-policy allkeys-lfu")
            model.lfu = True
        for step in range(steps):
            if rng.random() < 0.4:
                session.wait(rng.choice([0.001, 0.25, 0.5, 1.0, 2.5]))
            key = rng.choice(KEYS)
            line = rng.choices(
                [f"SET {key} {rng.choice(VALUES)}", f"GET {key}", f"DEL {key}", f"EXISTS {key}", "DBSIZE",
                 f"EXPIRE {key} {rng.randrange(-1, 9)}", f"TTL {key}", "INFO memory",
                 f"CONFIG SET maxmemory {rng.choice([0, 0, 12, 25, 40, 80])}"],
                weights=[30, 25, 5, 4, 3, 18, 8, 5, 2],
            )[0]
            now = int(session.clock.now * 1000)
            self.assertEqual(session.do(line), model.run(line.split(), now), f"seed {seed}, {step}번째: {line}")
            self.check_inside(session, model)

    def check_inside(self, session: Session, model: Model) -> None:
        """세 자료구조가 같은 키를 가리키는지, 사용량이 다시 더한 값과 같은지 봅니다."""
        store = session.store
        self.assertEqual(store.used_memory, model.used())
        if store.maxmemory != 0:
            self.assertLessEqual(store.used_memory, store.maxmemory)
        expected = sorted(row.key for row in model.rows)
        self.assertEqual(sorted(store.keys()), expected)
        # 사용 순서 리스트에 든 레코드가 해시 맵의 레코드와 같은 객체여야 합니다.
        ordered = in_policy(store._policy)
        self.assertEqual(sorted(record.key for record in ordered), expected)
        expiring = 0
        for record in ordered:
            self.assertIs(store._find(record.key), record)
            expiring += record.expires_at is not None
        self.assertEqual(store._expiring, expiring)
        self.assertEqual(valid_entries(store), expiring)  # 키마다 유효한 힙 항목은 하나
        self.assertLessEqual(store.heap_size, max(17, expiring * 2))

    def test_lru(self) -> None:
        for seed in range(12):
            self.compare(seed, 2500, lfu=False)

    def test_lfu(self) -> None:
        for seed in range(12):
            self.compare(seed, 2500, lfu=True)


def valid_entries(store) -> int:
    """힙에서 지금도 맞는 항목의 수입니다."""
    total = 0
    for _, (key, expiry_id) in store._heap._items:
        total += store._match(key, expiry_id) is not None
    return total


def in_policy(policy) -> list:
    """정책이 맡고 있는 레코드를 모두 모읍니다."""
    lists = policy._groups if policy.name == "allkeys-lfu" else [policy._order]
    records = []
    for items in lists:
        forward = list(items.iter_forward())
        assert forward == list(items.iter_backward())[::-1]  # 양방향 연결이 맞는지도 봅니다.
        records += forward
    return records


if __name__ == "__main__":
    unittest.main()
