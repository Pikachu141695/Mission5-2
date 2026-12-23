"""Mini Redis: 터미널에서 명령을 입력하는 키-값 저장소입니다. 메모리 상한과 만료 시간이 있습니다."""

import io
import sys

from store import Store

PROMPT = "mini-redis> "
INTEGER_ERROR = "(error) ERR value is not an integer or out of range"
OOM_ERROR = "(error) OOM command not allowed when used_memory > 'maxmemory'"


def tokenize(line: str) -> list[str]:
    """공백으로 나눕니다. 큰따옴표로 감싼 부분은 공백이 있어도 한 덩어리입니다."""
    tokens: list[str] = []
    i = 0
    while i < len(line):
        if line[i].isspace():
            i += 1
            continue
        if line[i] == '"':
            end = _closing_quote(line, i + 1)
            if end != -1:
                tokens.append(line[i + 1 : end])  # 따옴표는 빼고 담습니다.
                i = end + 1
                continue
        # 따옴표가 아니거나 짝이 없으면 다음 공백까지를 그대로 읽습니다.
        start = i
        while i < len(line) and not line[i].isspace():
            i += 1
        tokens.append(line[start:i])
    return tokens


def _closing_quote(line: str, start: int) -> int:
    """뒤에 공백이나 줄 끝이 오는 첫 큰따옴표의 위치입니다. 없으면 -1입니다."""
    for i in range(start, len(line)):
        if line[i] == '"' and (i + 1 == len(line) or line[i + 1].isspace()):
            return i
    return -1


def split_command(tokens: list[str]) -> tuple[str, list[str]]:
    """명령 이름과 인자를 나눕니다. CONFIG SET, INFO memory는 두 단어가 이름입니다."""
    first = tokens[0].lower()
    if (first == "config" or first == "info") and len(tokens) > 1:
        return f"{tokens[0]} {tokens[1]}", tokens[2:]
    return tokens[0], tokens[1:]


def argument_count(command: str) -> int | None:
    """명령에 필요한 인자 수입니다. 모르는 명령이면 None입니다."""
    match command:
        case "set" | "expire" | "config set":
            return 2
        case "get" | "del" | "exists" | "ttl" | "config get":
            return 1
        case "config" | "info":  # 뒤에 와야 할 단어가 없는 경우입니다.
            return 1
        case "dbsize" | "keys" | "info memory" | "exit" | "quit":
            return 0
        case _:
            return None


def execute(store: Store, tokens: list[str]) -> str:
    """명령 하나를 처리하고 출력할 문자열을 돌려줍니다."""
    # 어떤 명령이든 만료된 키부터 비웁니다. 아래 명령들은 만료를 신경 쓰지 않아도 됩니다.
    store.remove_expired()

    name, args = split_command(tokens)
    command = name.lower()  # 대소문자를 구분하지 않습니다.

    # 오류 메시지에는 사용자가 입력한 그대로(name)를 씁니다.
    expected = argument_count(command)
    if expected is None:
        return unknown_command(name)
    if len(args) != expected:
        return f"(error) ERR wrong number of arguments for '{name}' command"

    match command:
        case "set":
            return "OK" if store.put(args[0], args[1]) else OOM_ERROR
        case "get":
            value = store.get(args[0])
            return "(nil)" if value is None else f'"{value}"'
        case "del":
            return f"(integer) {int(store.delete(args[0]))}"
        case "exists":
            return f"(integer) {int(store.contains(args[0]))}"
        case "dbsize":
            return f"(integer) {len(store)}"
        case "expire":
            seconds = parse_integer(args[1])
            if seconds is None:
                return INTEGER_ERROR
            return f"(integer) {int(store.expire(args[0], seconds))}"
        case "ttl":
            return f"(integer) {store.ttl(args[0])}"
        case "config set":
            return set_config(store, name, args[0], args[1])
        case "config get":
            return get_config(store, name, args[0])
        case "info memory":
            return format_memory(store)
        case _:  # 남은 명령은 keys입니다. exit, quit은 run에서 처리합니다.
            return format_list(store.keys())


def set_config(store: Store, name: str, option: str, value: str) -> str:
    """CONFIG SET: 메모리 상한(maxmemory)이나 비우는 기준(maxmemory-policy)을 정합니다."""
    match option.lower():
        case "maxmemory":
            limit = parse_integer(value)
            if limit is None or limit < 0:
                return INTEGER_ERROR
            store.set_maxmemory(limit)
            return "OK"
        case "maxmemory-policy":
            if store.use_policy(value.lower()):
                return "OK"
            return unknown_command(f"{name} {option} {value}")
        case _:
            return unknown_command(f"{name} {option}")


def get_config(store: Store, name: str, option: str) -> str:
    """CONFIG GET: 설정 이름과 지금 값을 보여 줍니다."""
    match option.lower():
        case "maxmemory":
            return format_list(["maxmemory", str(store.maxmemory)])
        case "maxmemory-policy":
            return format_list(["maxmemory-policy", store.policy_name])
        case _:
            return unknown_command(f"{name} {option}")


def parse_integer(text: str) -> int | None:
    """정수로 바꿉니다. 정수가 아니거나 64비트 범위를 벗어나면 None입니다."""
    # int()는 "1_000"이나 전각 숫자도 받으므로, 0-9와 맨 앞의 -만 있는지 먼저 봅니다.
    digits = text[1:] if text.startswith("-") else text
    if not (digits.isascii() and digits.isdecimal()) or len(digits) > 19:
        return None
    number = int(text)
    return number if -(2**63) <= number < 2**63 else None


def unknown_command(name: str) -> str:
    """모르는 명령이나 설정 이름의 오류 문자열입니다."""
    return f"(error) ERR unknown command '{name}'"


def format_memory(store: Store) -> str:
    """INFO memory의 세 줄입니다."""
    return (
        f"used_memory:{store.used_memory}\n"
        f"maxmemory:{store.maxmemory}\n"
        f"evicted_keys:{store.evicted_keys}"
    )


def format_list(items: list[str]) -> str:
    """번호를 붙여 한 줄에 하나씩 보여 줍니다. KEYS와 CONFIG GET이 씁니다."""
    if len(items) == 0:
        return "(empty array)"
    lines: list[str] = []
    for number, item in enumerate(items, start=1):
        lines.append(f'{number}. "{item}"')
    return "\n".join(lines)


def run() -> None:
    """입력을 한 줄씩 받아 처리하는 반복(REPL)입니다."""
    store = Store()
    while True:
        try:
            tokens = tokenize(input(PROMPT))
            if len(tokens) == 0:  # 빈 줄은 넘어갑니다.
                continue
            command = tokens[0].lower()
            if len(tokens) == 1 and (command == "exit" or command == "quit"):
                return
            print(execute(store, tokens))
        except (EOFError, KeyboardInterrupt):  # Ctrl-D(Windows는 Ctrl-Z), Ctrl-C
            print()
            return


if __name__ == "__main__":
    # UTF-8로 읽을 수 없는 입력이 들어와도 멈추지 않게 합니다.
    if isinstance(sys.stdin, io.TextIOWrapper):
        sys.stdin.reconfigure(errors="replace")
    run()
