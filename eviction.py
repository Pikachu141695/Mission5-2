"""상한을 넘었을 때 비울 키를 고르는 기준입니다. 기본은 LRU, 보너스로 LFU가 있습니다.

Store는 두 정책을 똑같이 네 함수로만 다룹니다. 그래서 정책을 바꿔도 비우는 흐름은 그대로입니다.
  add(record)    저장된 키를 맡습니다.
  touch(record)  조회된 키의 순서를 갱신합니다.
  remove(record) 지워진 키를 뺍니다.
  victim()       다음에 비울 키를 알려 줍니다. 지우지는 않습니다.
"""

from linked_list import LinkedList
from record import Record

MAX_USES = 255  # LFU가 세는 최대 횟수. 묶음 수가 고정되어 비울 키를 찾는 시간이 늘지 않습니다.


class LruPolicy:
    """가장 오래 사용하지 않은 키를 고릅니다(Least Recently Used)."""

    name = "allkeys-lru"

    def __init__(self) -> None:
        # 앞(head)이 가장 최근에 쓴 키, 뒤(tail)가 가장 오래 쓰지 않은 키입니다.
        self._order = LinkedList()

    def add(self, record: Record) -> None:
        """저장한 키를 맨 앞에 넣습니다. O(1)"""
        # 노드를 레코드에 적어 두면 다음부터는 리스트를 훑지 않고 바로 찾습니다.
        record.node = self._order.insert_front(record)

    def touch(self, record: Record) -> None:
        """조회된 키를 맨 앞(가장 최근)으로 옮깁니다. O(1)"""
        assert record.node is not None  # 저장된 레코드에는 항상 노드가 있습니다.
        self._order.move_to_front(record.node)

    def remove(self, record: Record) -> None:
        """지워진 키를 사용 순서에서 뺍니다. O(1)"""
        assert record.node is not None
        self._order.remove(record.node)
        record.node = None

    def victim(self) -> Record:
        """맨 뒤(가장 오래 쓰지 않은) 키를 알려 줍니다. O(1)"""
        assert self._order.tail is not None  # 저장된 키가 있을 때만 부릅니다.
        return self._order.tail.value


class LfuPolicy:
    """가장 적게 사용한 키를 고릅니다(Least Frequently Used).

    횟수가 같은 키끼리는 그중 가장 오래 사용하지 않은 키를 고릅니다.
    """

    name = "allkeys-lfu"

    def __init__(self) -> None:
        # _groups[n]은 n번 사용한 레코드의 리스트입니다. 각 리스트는 앞쪽이 최근입니다.
        self._groups: list[LinkedList] = []
        for _ in range(MAX_USES + 1):
            self._groups.append(LinkedList())

    def add(self, record: Record) -> None:
        """사용 횟수를 1 늘리고 그 횟수 묶음의 맨 앞에 넣습니다."""
        # 저장도 한 번 사용한 것으로 셉니다.
        record.uses = min(record.uses + 1, MAX_USES)
        record.node = self._groups[record.uses].insert_front(record)

    def touch(self, record: Record) -> None:
        """조회된 키의 횟수를 늘립니다."""
        # n번 묶음에서 빼서 n+1번 묶음에 넣습니다.
        self.remove(record)
        self.add(record)

    def remove(self, record: Record) -> None:
        """지워진 키를 자기 묶음에서 뺍니다."""
        assert record.node is not None
        self._groups[record.uses].remove(record.node)
        record.node = None

    def victim(self) -> Record:
        """횟수가 가장 적은 묶음의 맨 뒤 키를 알려 줍니다."""
        # 횟수가 적은 묶음부터 봅니다. 묶음은 키 수와 상관없이 최대 255개입니다.
        for group in self._groups:
            if group.tail is not None:
                return group.tail.value
        raise IndexError("저장된 키가 없습니다.")


Policy = LruPolicy | LfuPolicy


def create_policy(name: str) -> Policy | None:
    """이름에 맞는 정책을 만듭니다. 모르는 이름이면 None입니다."""
    match name:
        case LruPolicy.name:
            return LruPolicy()
        case LfuPolicy.name:
            return LfuPolicy()
        case _:
            return None
