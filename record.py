"""키 하나의 정보를 모아 둔 레코드입니다. 해시 맵이 값 자리에 이 객체를 담습니다."""

from linked_list import Node


def byte_size(text: str) -> int:
    """UTF-8로 바꿨을 때의 바이트 수입니다. 영문 한 글자는 1, 한글 한 글자는 3입니다."""
    # surrogatepass: hash_map.py와 같은 이유로, 깨진 글자가 섞여도 오류 없이 셉니다.
    return len(text.encode("utf-8", "surrogatepass"))


class Record:
    """키, 값과 함께 크기, 만료 시각, 사용 순서에서의 위치를 기억합니다."""

    def __init__(self, key: str, value: str) -> None:
        self.key = key
        self.value = value
        self.size = byte_size(key) + byte_size(value)  # used_memory에 더해지는 크기
        self.expires_at: int | None = None  # 만료 시각(밀리초). None이면 만료가 없습니다.
        self.expiry_id = 0  # 지금 유효한 힙 항목의 번호. 만료가 없으면 0입니다.
        self.node: Node | None = None  # 사용 순서 리스트에서 이 레코드가 든 노드
        self.uses = 0  # 사용 횟수. LFU 정책만 씁니다.
