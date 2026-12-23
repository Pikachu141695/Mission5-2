"""이중 연결 리스트. 노드를 알고 있으면 삽입, 삭제, 이동이 모두 O(1)입니다."""

from typing import Any, Iterator


class Node:
    """값 하나와 앞뒤 노드를 가리키는 칸입니다."""

    def __init__(self, value: Any) -> None:
        self.value = value
        self.prev: Node | None = None
        self.next: Node | None = None
        self.owner: LinkedList | None = None  # 이 노드가 들어 있는 리스트


class LinkedList:
    def __init__(self) -> None:
        self.head: Node | None = None  # 맨 앞
        self.tail: Node | None = None  # 맨 뒤
        self._size = 0

    def __len__(self) -> int:
        return self._size

    # 삽입: 만든 노드를 돌려주므로 나중에 탐색 없이 지우거나 옮길 수 있습니다.
    def insert_front(self, value: Any) -> Node:
        node = Node(value)
        self._link_front(node)
        return node

    def insert_back(self, value: Any) -> Node:
        node = Node(value)
        self._link_back(node)
        return node

    # 삭제: 값을 돌려줍니다. 비어 있으면 IndexError가 납니다.
    def delete_front(self) -> Any:
        if self.head is None:
            raise IndexError("빈 리스트에서는 삭제할 수 없습니다.")
        return self.remove(self.head)

    def delete_back(self) -> Any:
        if self.tail is None:
            raise IndexError("빈 리스트에서는 삭제할 수 없습니다.")
        return self.remove(self.tail)

    def remove(self, node: Node) -> Any:
        """이 리스트에 있는 노드를 떼어 냅니다."""
        self._check(node)
        # 앞 노드와 뒤 노드를 서로 이어 줍니다. 앞이나 뒤가 없으면 head, tail을 바꿉니다.
        if node.prev is None:
            self.head = node.next
        else:
            node.prev.next = node.next
        if node.next is None:
            self.tail = node.prev
        else:
            node.next.prev = node.prev
        node.prev = node.next = node.owner = None
        self._size -= 1
        return node.value

    def move_to_front(self, node: Node) -> None:
        """노드를 맨 앞으로 옮깁니다. 같은 노드 객체를 계속 씁니다."""
        self._check(node)
        if node is self.head:
            return
        self.remove(node)
        self._link_front(node)

    # 순회: 앞에서 뒤로, 뒤에서 앞으로 값을 하나씩 내보냅니다.
    def iter_forward(self) -> Iterator[Any]:
        node = self.head
        while node is not None:
            yield node.value
            node = node.next

    def iter_backward(self) -> Iterator[Any]:
        node = self.tail
        while node is not None:
            yield node.value
            node = node.prev

    def iter_nodes(self) -> Iterator[Node]:
        """노드 자체가 필요할 때(예: 검색 후 삭제) 씁니다."""
        node = self.head
        while node is not None:
            yield node
            node = node.next

    # 지워진 노드나 다른 리스트의 노드를 넘기면 연결이 깨지므로 막습니다.
    def _check(self, node: Node) -> None:
        if node.owner is not self:
            raise ValueError("이 리스트에 없는 노드입니다.")

    def _link_front(self, node: Node) -> None:
        node.owner = self
        node.next = self.head
        if self.head is None:  # 빈 리스트면 앞이자 뒤입니다.
            self.tail = node
        else:
            self.head.prev = node
        self.head = node
        self._size += 1

    def _link_back(self, node: Node) -> None:
        node.owner = self
        node.prev = self.tail
        if self.tail is None:
            self.head = node
        else:
            self.tail.next = node
        self.tail = node
        self._size += 1
