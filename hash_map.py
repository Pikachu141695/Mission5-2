"""체이닝 방식 해시 맵. 문자열 키와 문자열 값을 저장합니다."""

from linked_list import LinkedList, Node

INITIAL_BUCKETS = 8
MAX_LOAD_FACTOR = 0.75


class Entry:
    """체인에 담는 키와 값 한 쌍입니다."""

    def __init__(self, key: str, value: str) -> None:
        self.key = key
        self.value = value


def hash_key(key: str) -> int:
    """FNV-1a 32비트 해시입니다."""
    result = 2166136261  # FNV 시작값
    # surrogatepass: 깨진 글자가 섞여도 오류 없이 바이트로 바꿉니다.
    for byte in key.encode("utf-8", "surrogatepass"):
        result ^= byte  # 바이트를 섞고
        result = (result * 16777619) & 0xFFFFFFFF  # 소수를 곱한 뒤 32비트만 남깁니다.
    return result


class HashMap:
    def __init__(self) -> None:
        # 버킷 배열: 칸마다 체인(LinkedList) 또는 None
        self._buckets: list[LinkedList | None] = [None] * INITIAL_BUCKETS
        self._size = 0

    def __len__(self) -> int:
        return self._size

    @property
    def bucket_count(self) -> int:
        return len(self._buckets)

    @property
    def load_factor(self) -> float:
        return self._size / len(self._buckets)

    def index_of(self, key: str) -> int:
        """키가 들어갈 버킷 번호입니다."""
        return hash_key(key) % len(self._buckets)

    def put(self, key: str, value: str) -> None:
        node = self._find(key)
        if node is not None:  # 같은 키는 값만 바꿉니다.
            node.value.value = value
            return
        self._add(self._buckets, Entry(key, value))
        self._size += 1
        if self.load_factor > MAX_LOAD_FACTOR:  # 저장한 뒤에 확인합니다.
            self._resize(len(self._buckets) * 2)

    def get(self, key: str) -> str | None:
        """없는 키면 None을 돌려줍니다."""
        node = self._find(key)
        if node is None:
            return None
        entry: Entry = node.value
        return entry.value

    def delete(self, key: str) -> bool:
        """지웠으면 True, 없는 키면 False입니다."""
        node = self._find(key)
        if node is None:
            return False
        chain = self._buckets[self.index_of(key)]
        assert chain is not None  # 노드를 찾았으므로 체인이 있습니다.
        chain.remove(node)
        self._size -= 1
        return True

    def contains(self, key: str) -> bool:
        return self._find(key) is not None

    def keys(self) -> list[str]:
        """버킷 번호 순서로 모든 키를 모읍니다. 저장한 순서가 아닙니다."""
        result: list[str] = []
        for i in range(len(self._buckets)):
            chain = self._buckets[i]
            if chain is not None:
                for entry in chain.iter_forward():
                    result.append(entry.key)
        return result

    # 키가 있을 버킷 하나의 체인만 차례로 비교합니다.
    def _find(self, key: str) -> Node | None:
        chain = self._buckets[self.index_of(key)]
        if chain is not None:
            for node in chain.iter_nodes():
                if node.value.key == key:
                    return node
        return None

    # 주어진 배열의 알맞은 칸에 넣습니다. 번호는 그 배열의 길이로 계산합니다.
    def _add(self, buckets: list[LinkedList | None], entry: Entry) -> None:
        index = hash_key(entry.key) % len(buckets)
        chain = buckets[index]
        if chain is None:
            chain = LinkedList()
            buckets[index] = chain
        chain.insert_back(entry)

    def _resize(self, new_count: int) -> None:
        # 새 배열에 모두 옮긴 다음에 교체합니다.
        new_buckets: list[LinkedList | None] = [None] * new_count
        for i in range(len(self._buckets)):
            chain = self._buckets[i]
            if chain is not None:
                for entry in chain.iter_forward():
                    self._add(new_buckets, entry)
        self._buckets = new_buckets
