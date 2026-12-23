"""배열로 만든 최소 힙. 우선순위가 가장 작은 항목이 맨 앞에 옵니다."""

from typing import Any


class MinHeap:
    def __init__(self) -> None:
        # i번 칸의 부모는 (i-1)//2, 자식은 2i+1과 2i+2입니다.
        self._items: list[tuple[float, Any]] = []

    def __len__(self) -> int:
        return len(self._items)

    def push(self, priority: float, value: Any) -> None:
        self._items.append((priority, value))  # 맨 뒤에 넣고
        self._sift_up(len(self._items) - 1)  # 제자리까지 올립니다.

    def peek(self) -> tuple[float, Any]:
        """가장 작은 항목을 보기만 합니다. 비어 있으면 IndexError가 납니다."""
        if len(self._items) == 0:
            raise IndexError("빈 힙입니다.")
        return self._items[0]

    def pop(self) -> tuple[float, Any]:
        """가장 작은 항목을 꺼냅니다. 비어 있으면 IndexError가 납니다."""
        top = self.peek()
        last = self._items.pop()  # 맨 뒤 항목을 떼어
        if len(self._items) > 0:
            self._items[0] = last  # 맨 앞에 놓고
            self._sift_down(0)  # 제자리까지 내립니다.
        return top

    # 부모보다 작으면 자리를 바꾸며 올라갑니다. 값은 비교하지 않고 우선순위만 봅니다.
    def _sift_up(self, index: int) -> None:
        items = self._items
        while index > 0:
            parent = (index - 1) // 2
            if items[index][0] >= items[parent][0]:
                break
            items[index], items[parent] = items[parent], items[index]
            index = parent

    # 두 자식 중 더 작은 쪽과 바꾸며 내려갑니다.
    def _sift_down(self, index: int) -> None:
        items = self._items
        while True:
            smallest = index
            left = 2 * index + 1
            right = left + 1
            if left < len(items) and items[left][0] < items[smallest][0]:
                smallest = left
            if right < len(items) and items[right][0] < items[smallest][0]:
                smallest = right
            if smallest == index:
                return
            items[index], items[smallest] = items[smallest], items[index]
            index = smallest
