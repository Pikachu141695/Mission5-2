"""제약 확인: 모든 .py 파일의 구문을 읽어, 금지된 기능을 쓴 곳이 있는지 찾습니다."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FORBIDDEN_NAMES = ["dict", "set", "frozenset", "hash", "OrderedDict", "defaultdict", "Counter", "deque"]
FORBIDDEN_MODULES = ["collections", "heapq"]
FORBIDDEN_METHODS = ["index", "count"]  # 키 조회를 대신할 수 있는 list의 메서드
BUCKET_ARRAYS = ["_buckets", "buckets", "new_buckets"]  # hash_map.py의 버킷 배열 이름

# 검사기가 정말 찾아내는지 확인하려고 일부러 어긴 코드입니다. 한 줄에 하나씩 어깁니다.
BAD_CODE = """\
import collections
from heapq import heappush
a = {}
b = {1, 2}
c = dict()
d = hash("k")
e = "k" in a
f = [1].index(1)
g = self._buckets.append(1)
for chain in self._buckets: pass
h = self._buckets[1:]
i = {k: 1 for k in b}
"""


def one_of(name: str | None, names: list[str]) -> bool:
    for item in names:
        if item == name:
            return True
    return False


def is_buckets(node: ast.AST) -> bool:
    """버킷 배열을 가리키는 이름(self._buckets, buckets 등)인지 봅니다."""
    match node:
        case ast.Attribute(attr=name) | ast.Name(id=name):
            return one_of(name, BUCKET_ARRAYS)
    return False


def problem_of(node: ast.AST) -> str | None:
    """구문 하나가 제약을 어기면 이유를, 괜찮으면 None을 돌려줍니다."""
    match node:
        case ast.Import(names=[alias, *_]) if one_of(alias.name.split(".")[0], FORBIDDEN_MODULES):
            return f"{alias.name} 모듈"
        case ast.ImportFrom(module=str(module)) if one_of(module.split(".")[0], FORBIDDEN_MODULES):
            return f"{module} 모듈"
        case ast.Name(id=name) if one_of(name, FORBIDDEN_NAMES):
            return f"{name} 이름"
        case ast.Dict() | ast.DictComp():
            return "dict 리터럴"
        case ast.Set() | ast.SetComp():
            return "set 리터럴"
        case ast.Compare(ops=ops):
            for op in ops:
                if isinstance(op, ast.In | ast.NotIn):
                    return "in 비교"
        case ast.Call(func=ast.Attribute(attr=name)) if one_of(name, FORBIDDEN_METHODS):
            return f"{name} 메서드"
        case ast.Attribute(value=owner) if is_buckets(owner):
            return "버킷 배열의 메서드"
        case ast.For(iter=target) | ast.comprehension(iter=target) if is_buckets(target):
            return "버킷 배열 직접 반복"
        case ast.Subscript(value=owner, slice=ast.Slice()) if is_buckets(owner):
            return "버킷 배열 자르기"
    return None


def find_problems(source: str) -> list[str]:
    """어긴 곳을 '몇 행 무엇' 형태로 줄 번호 순서대로 모읍니다."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        problem = problem_of(node)
        if problem is not None:
            found.append((getattr(node, "lineno", 0), problem))
    return [f"{line}행 {problem}" for line, problem in sorted(found)]


def imported_modules(source: str) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        match node:
            case ast.Import(names=aliases):
                names += [alias.name for alias in aliases]
            case ast.ImportFrom(module=str(module)):
                names.append(module)
    return names


def main() -> int:
    caught = find_problems(BAD_CODE)
    print(f"검사기 확인: 일부러 어긴 {len(BAD_CODE.splitlines())}줄에서 찾은 것 {len(caught)}건")
    print(f"  {', '.join(caught)}")
    total = 0
    for path in sorted(ROOT.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        problems = find_problems(source)
        total += len(problems)
        print(f"{path.relative_to(ROOT).as_posix()}: {len(problems)}건 · import {', '.join(imported_modules(source)) or '없음'}")
        for problem in problems:
            print(f"  {problem}")
    print(f"금지 기능 합계 {total}건")
    return total


if __name__ == "__main__":
    raise SystemExit(1 if main() > 0 else 0)
