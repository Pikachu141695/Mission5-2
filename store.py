"""메모리 상한, 사용 순서, 만료 시간을 함께 관리하는 저장소입니다.

세 자료구조(5-1의 모듈)를 고치지 않고 이어 씁니다.
  HashMap    키 -> 레코드. 키로 레코드를 찾습니다.
  LinkedList 사용 순서. eviction.py의 정책이 비울 키를 고를 때 씁니다.
  MinHeap    (만료 시각, (키, 번호)). 가장 먼저 만료될 항목이 맨 위에 있습니다.
"""

import time
from typing import Callable

from eviction import LruPolicy, Policy, create_policy
from hash_map import HashMap
from min_heap import MinHeap
from record import Record

HEAP_SLACK = 16  # 힙이 이 길이 이하면 오래된 항목이 섞여 있어도 정리하지 않습니다.


class Store:
    """명령 하나를 처리하기 전에 remove_expired()를 먼저 불러야 합니다(main.py의 execute)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        # HashMap의 타입 표시는 str 값이지만 값을 들여다보지 않으므로 레코드도 담을 수 있습니다.
        self._records = HashMap()
        self._policy: Policy = LruPolicy()
        self._heap = MinHeap()
        self._expiring = 0  # 만료가 걸린 키의 수. 힙에 있는 유효한 항목의 수와 같습니다.
        self._last_expiry_id = 0  # 힙에 넣을 때마다 1씩 늘리는 번호
        self._clock = clock  # monotonic: 컴퓨터 시각을 바꿔도 거꾸로 가지 않는 시계
        self._now = 0  # 지금 처리하는 명령의 시각(밀리초)

        self.used_memory = 0  # 저장된 키와 값의 바이트 합
        self.maxmemory = 0  # 상한. 0이면 무제한입니다.
        self.evicted_keys = 0  # 상한 때문에 비운 키의 누적 수

    # ---- 데이터 명령 ----

    def put(self, key: str, value: str) -> bool:
        """SET. 저장하면 True, 키와 값 한 쌍이 상한보다 크면 False입니다."""
        record = Record(key, value)
        if self.maxmemory != 0 and record.size > self.maxmemory:
            return False  # 아무것도 바꾸기 전에 거절하므로 원래 값과 만료가 그대로 남습니다.

        # 덮어쓰기는 옛 레코드를 통째로 지우고 새로 넣는 것입니다. 그래서 만료도 함께 풀립니다.
        old = self._find(key)
        if old is not None:
            record.uses = old.uses
            self._remove(old)

        # 자리를 먼저 만들고 넣습니다. 사용량이 잠깐이라도 상한을 넘지 않고,
        # 방금 저장하는 키가 비울 대상으로 뽑히지도 않습니다.
        self._make_room(record.size)
        self._records.put(key, record)  # type: ignore[arg-type]
        self._policy.add(record)
        self.used_memory += record.size
        return True

    def get(self, key: str) -> str | None:
        """GET. 값을 돌려주고 가장 최근에 쓴 키로 표시합니다. 없는 키면 None입니다."""
        record = self._find(key)
        if record is None:
            return None
        self._policy.touch(record)
        return record.value

    def delete(self, key: str) -> bool:
        """DEL. 지웠으면 True, 없는 키면 False입니다."""
        record = self._find(key)
        if record is None:
            return False
        self._remove(record)
        return True

    # 아래 세 함수는 사용 순서를 바꾸지 않습니다(touch를 부르지 않습니다).
    def contains(self, key: str) -> bool:
        """EXISTS."""
        return self._find(key) is not None

    def __len__(self) -> int:
        """DBSIZE."""
        return len(self._records)

    def keys(self) -> list[str]:
        """KEYS."""
        return self._records.keys()

    # ---- 만료 시간 ----

    def remove_expired(self) -> None:
        """만료 시각이 지난 키를 모두 비웁니다. 모든 명령보다 먼저 부릅니다."""
        # 시계는 명령마다 한 번만 읽습니다. 한 명령 안에서 키가 살았다 죽었다 하지 않습니다.
        self._now = int(self._clock() * 1000)
        while len(self._heap) > 0:
            expires_at, (key, expiry_id) = self._heap.peek()
            if expires_at > self._now:
                return  # 가장 이른 것이 아직이면 나머지는 볼 필요가 없습니다.
            self._heap.pop()
            record = self._match(key, expiry_id)
            if record is not None:
                self._remove(record)  # 만료이므로 evicted_keys는 세지 않습니다.

    def expire(self, key: str, seconds: int) -> bool:
        """EXPIRE. 만료를 걸었으면 True, 없는 키면 False입니다."""
        record = self._find(key)
        if record is None:
            return False
        if seconds <= 0:  # 이미 지난 시각이므로 힙에 넣지 않고 바로 지웁니다.
            self._remove(record)
            return True
        self._cancel_expiry(record)
        # 항목마다 새 번호를 붙입니다. 같은 시각을 다시 걸어도 옛 항목은 유효하지 않습니다.
        self._last_expiry_id += 1
        record.expiry_id = self._last_expiry_id
        record.expires_at = self._now + seconds * 1000
        self._expiring += 1
        self._heap.push(record.expires_at, (key, record.expiry_id))
        return True

    def ttl(self, key: str) -> int:
        """TTL. 남은 초(올림)입니다. 만료가 없으면 -1, 없는 키면 -2입니다."""
        record = self._find(key)
        if record is None:
            return -2
        if record.expires_at is None:
            return -1
        # 올림: 1밀리초라도 남았으면 1초입니다. 정수로만 계산해 소수 오차가 없습니다.
        return (record.expires_at - self._now + 999) // 1000

    @property
    def heap_size(self) -> int:
        """힙에 든 항목 수입니다. 오래된 항목도 셉니다."""
        return len(self._heap)

    # ---- 메모리 상한 ----

    def set_maxmemory(self, limit: int) -> None:
        """CONFIG SET maxmemory. 이미 저장된 데이터가 새 상한을 넘으면 바로 비웁니다."""
        self.maxmemory = limit
        self._make_room(0)

    @property
    def policy_name(self) -> str:
        """지금 비울 키를 고르는 기준의 이름입니다."""
        return self._policy.name

    def use_policy(self, name: str) -> bool:
        """비울 키를 고르는 기준을 바꿉니다. 모르는 이름이면 False입니다."""
        if name == self._policy.name:
            return True
        policy = create_policy(name)
        if policy is None:
            return False
        # 먼저 비울 순서대로 옮겨 담아 순서를 잇습니다. 사용 횟수는 새로 셉니다.
        for _ in range(len(self._records)):
            record = self._policy.victim()
            self._policy.remove(record)
            record.uses = 0
            policy.add(record)
        self._policy = policy
        return True

    # ---- 안에서만 쓰는 함수 ----

    def _find(self, key: str) -> Record | None:
        """해시 맵에서 레코드를 찾습니다. 사용 순서는 건드리지 않습니다."""
        return self._records.get(key)  # type: ignore[return-value]

    def _make_room(self, incoming: int) -> None:
        """incoming 바이트를 더해도 상한을 넘지 않을 때까지 정책이 고른 키를 비웁니다."""
        while self.maxmemory != 0 and self.used_memory + incoming > self.maxmemory:
            self._remove(self._policy.victim())
            self.evicted_keys += 1

    def _remove(self, record: Record) -> None:
        """키 하나를 데이터, 사용 순서, 사용량, 만료 정보에서 한꺼번에 지웁니다.

        DEL, 덮어쓰기, 만료, 비우기가 모두 이 함수를 거치므로 한 곳만 빠지는 일이 없습니다.
        """
        self._records.delete(record.key)
        self._policy.remove(record)
        self.used_memory -= record.size
        self._cancel_expiry(record)

    def _cancel_expiry(self, record: Record) -> None:
        """만료를 없앱니다. 힙에 남은 항목은 찾아 지우지 않고 '오래된 항목'으로 둡니다."""
        if record.expires_at is None:
            return
        record.expires_at = None
        record.expiry_id = 0
        self._expiring -= 1
        # 오래된 항목이 유효한 항목보다 많아지면 힙을 새로 만듭니다.
        if len(self._heap) > max(HEAP_SLACK, self._expiring * 2):
            self._rebuild_heap()

    def _match(self, key: str, expiry_id: int) -> Record | None:
        """힙 항목이 지금도 맞으면 그 레코드를, 오래된 항목이면 None을 돌려줍니다.

        힙은 후보만 알려 줍니다. 레코드에 적힌 번호와 같아야 진짜입니다.
        키마다 유효한 항목이 하나뿐이라, 오래된 항목의 수를 정확히 셀 수 있습니다.
        """
        record = self._find(key)
        if record is not None and record.expiry_id == expiry_id:
            return record
        return None

    def _rebuild_heap(self) -> None:
        """유효한 항목만 새 힙으로 옮깁니다."""
        old = self._heap
        self._heap = MinHeap()
        while len(old) > 0:
            expires_at, (key, expiry_id) = old.pop()
            if self._match(key, expiry_id) is not None:
                self._heap.push(expires_at, (key, expiry_id))
