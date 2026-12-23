"""미션 문서 8장의 결과 예시를 글자까지 비교합니다."""

import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests.helpers import screen

ROOT = Path(__file__).resolve().parent.parent

# 예시의 첫 4개 화면은 한 번의 실행에서 이어집니다.
SCREEN_1 = """\
mini-redis> CONFIG SET maxmemory 20
OK
mini-redis> SET color red
OK
mini-redis> SET fruit apple
OK
mini-redis> SET city seoul
OK
mini-redis> GET color
(nil)
mini-redis> SET note this-value-is-longer-than-the-cap
(error) OOM command not allowed when used_memory > 'maxmemory'
"""
SCREEN_2 = """\
mini-redis> INFO memory
used_memory:19
maxmemory:20
evicted_keys:1
"""
SCREEN_3 = """\
mini-redis> EXPIRE fruit 5
(integer) 1
mini-redis> TTL fruit
(integer) 5
mini-redis> TTL city
(integer) -1
mini-redis> TTL none
(integer) -2
"""
SCREEN_4 = """\
mini-redis> EXPIRE city 60
(integer) 1
mini-redis> SET city busan
OK
mini-redis> TTL city
(integer) -1
mini-redis> GET fruit
(nil)
"""
SCREEN_5 = """\
mini-redis> CONFIG SET maxmemory 20
OK
mini-redis> SET color red
OK
mini-redis> SET fruit apple
OK
mini-redis> GET color
"red"
mini-redis> SET city seoul
OK
mini-redis> KEYS
1. "city"
2. "color"
"""
SCREEN_6 = """\
상한 20
저장 시도 6건
비운 키 3건
제거 수 3
확인 시점 사용량 18 (상한 이하)
"""
PROMPT = "mini-redis> "


def inputs(text: str) -> list[str | float]:
    """화면에서 입력한 줄만 뽑습니다."""
    lines: list[str | float] = []
    for line in text.splitlines():
        if line.startswith(PROMPT):
            lines.append(line.removeprefix(PROMPT))
    return lines


class ExampleTest(unittest.TestCase):
    def test_first_four_screens_in_one_run(self) -> None:
        steps = inputs(SCREEN_1 + SCREEN_2 + SCREEN_3 + SCREEN_4)
        steps.insert(len(steps) - 1, 5)  # 마지막 GET fruit 앞에서 5초를 보냅니다.
        self.assertEqual(screen(steps + ["exit"]), SCREEN_1 + SCREEN_2 + SCREEN_3 + SCREEN_4 + PROMPT + "exit\n")

    def test_lru_screen(self) -> None:
        # KEYS의 출력 순서는 자유이므로 두 줄의 순서만 맞춰서 비교합니다.
        swapped = SCREEN_5.replace('1. "city"\n2. "color"', '1. "color"\n2. "city"')
        self.assertEqual(screen(inputs(SCREEN_5) + ["exit"]), swapped + PROMPT + "exit\n")

    def test_check_limit_screen(self) -> None:
        done = subprocess.run(
            [sys.executable, "-X", "utf8", "check_limit.py"], cwd=ROOT, capture_output=True, encoding="utf-8"
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith(SCREEN_6), done.stdout)


class RealProcessTest(unittest.TestCase):
    def test_real_clock(self) -> None:
        """main.py를 따로 실행해 실제 시간으로 1초 만료를 확인합니다."""
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "main.py"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
        )
        assert process.stdin is not None
        process.stdin.write("SET 이름 서울\nINFO memory\nEXPIRE 이름 1\nTTL 이름\n")
        process.stdin.flush()
        time.sleep(1.5)
        output, _ = process.communicate("TTL 이름\nGET 이름\nexit\n", timeout=10)
        expected = [
            "OK", "used_memory:12\nmaxmemory:0\nevicted_keys:0", "(integer) 1", "(integer) 1",
            "(integer) -2", "(nil)", "",
        ]
        self.assertEqual(output, PROMPT + ("\n" + PROMPT).join(expected))
        self.assertEqual(process.returncode, 0)


if __name__ == "__main__":
    unittest.main()
