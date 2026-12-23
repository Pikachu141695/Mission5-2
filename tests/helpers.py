"""테스트에서 함께 쓰는 도구입니다."""

import io
from contextlib import redirect_stdout
from unittest.mock import patch

import main
from store import Store


class FakeClock:
    """시험용 시계입니다. advance를 부른 만큼만 시간이 흐릅니다."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class Session:
    """저장소 하나에 명령을 차례로 보내고 출력 문자열을 받습니다."""

    def __init__(self, start: float = 1000.0) -> None:
        self.clock = FakeClock(start)
        self.store = Store(self.clock)

    def do(self, line: str) -> str:
        return main.execute(self.store, main.tokenize(line))

    def wait(self, seconds: float) -> None:
        self.clock.advance(seconds)


def screen(steps: list[str | float]) -> str:
    """main.run()을 실행한 터미널 화면을 그대로 만듭니다. 숫자는 그만큼 시간을 보냅니다."""
    clock = FakeClock()
    out = io.StringIO()
    position = 0

    def typed(prompt: str) -> str:
        nonlocal position
        while position < len(steps) and not isinstance(steps[position], str):
            clock.advance(steps[position])
            position += 1
        if position == len(steps):
            raise EOFError
        line = steps[position]
        position += 1
        out.write(f"{prompt}{line}\n")  # 터미널처럼 입력한 글자도 화면에 남깁니다.
        return line

    with patch("builtins.input", typed), patch("main.Store", lambda: Store(clock)):
        with redirect_stdout(out):
            main.run()
    return out.getvalue()
