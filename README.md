# Mission 5-2 · 오래된 데이터를 알아서 비우는 Mini Redis

[Mission 5-1](https://github.com/Pikachu141695/Mission5-1)의 Mini Redis에 데이터를 지우는 규칙 두 가지를 더했습니다. 메모리 상한을 넘으면 가장 오래 사용하지 않은 키부터 지우고(LRU), 키에 유효 시간을 걸면 시간이 지난 뒤 지웁니다(TTL). 5-1의 자료구조 모듈 3개는 고치지 않고 그대로 씁니다. 표준 라이브러리만 쓰므로 설치할 것이 없습니다.

- 저장소: <https://github.com/Pikachu141695/Mission5-2>
- 필요한 버전: Python 3.10 이상
- 문서의 출력을 얻은 환경: Docker 컨테이너(Ubuntu 22.04.5, Python 3.10.12)에서 저장소를 새 폴더에 복사해 실행했습니다. Python 3.13.18(Ubuntu 24.04.5)에서도 버전 표시, 걸린 시간, 테스트 이름 표기를 빼면 출력이 같았습니다(시간과 메모리를 재는 `check_scale.py`의 값은 환경마다 다릅니다).

## 요구사항과 증거

| 요구사항 | 구현 위치 | 결정적인 출력 | 설명 |
| --- | --- | --- | --- |
| `CONFIG SET maxmemory`. 0은 무제한, 음수와 비정수는 오류 | `main.py`의 `set_config`, `parse_integer` | `CONFIG SET maxmemory -1` → `(error) ERR value is not an integer or out of range` | [실행 기록 7](docs/run.md#7-설정값과-인자의-오류) |
| 새 상한을 넘으면 바로 비우기 | `store.py`의 `set_maxmemory` | 상한을 11로 낮추면 `used_memory:10`, `evicted_keys:2` | [실행 기록 5](docs/run.md#5-상한을-현재-사용량보다-낮추기) |
| `INFO memory`의 세 값 | `main.py`의 `format_memory` | `used_memory:19` / `maxmemory:20` / `evicted_keys:1` | [실행 화면](#실행-화면) |
| 사용량은 키와 값의 UTF-8 바이트 합 | `record.py`의 `byte_size` | `SET 이름 서울` 뒤 `used_memory`가 5에서 17 | [실행 기록 6](docs/run.md#6-한글의-바이트-수) |
| 넘으면 가장 오래 쓰지 않은 키부터 제거 | `eviction.py`의 `LruPolicy`, `store.py`의 `_make_room` | `color`를 조회한 뒤 넘기면 `KEYS`에 `"color"`, `"city"` | [목표 1](#목표-1-해시-맵과-이중-연결-리스트로-사용-순서를-한-번에-갱신) |
| `evicted_keys` 누적, 만료는 제외 | `_make_room` | 만료로 자리가 나면 `evicted_keys:0` | [상한 기록 3](docs/verification-limit.md#3-분석-evicted_keys는-실제로-지워진-키-수와-같은가) |
| 한 쌍이 상한보다 크면 OOM, 원래 값 유지 | `store.py`의 `put` | OOM 뒤에도 `GET k`가 `"hello"` | [실행 기록 4](docs/run.md#4-oom-새-키와-기존-키-덮어쓰기) |
| 해시 맵 + 이중 연결 리스트, 순서 갱신 O(1) | `Record.node`, `move_to_front` | `GET` 평균: 키 1,000개 3.3, 100만 개 6.4마이크로초 | [목표 1](#목표-1-해시-맵과-이중-연결-리스트로-사용-순서를-한-번에-갱신) |
| `EXPIRE`는 1 또는 0, 0 이하는 즉시 만료 | `store.py`의 `expire` | `EXPIRE k 0` → `(integer) 1`, 이어서 `GET k` → `(nil)` | [경계 기록 6](docs/verification-expire.md#6-expire의-0과-음수는-즉시-만료) |
| `TTL`은 남은 초, `-1`, `-2` | `ttl` | `(integer) 5`, `(integer) -1`, `(integer) -2` | [실행 화면](#실행-화면) |
| 남은 시간은 올림 | `ttl` | 약 0.5초 남았을 때 `(integer) 1` | [경계 기록 1](docs/verification-expire.md#1-만료된-키를-조회하면-nil) |
| 최소 힙으로 관리, 모든 명령 전에 만료 확인 | `remove_expired`, `main.py`의 `execute` | 건 순서 `c a b`, 사라진 순서 `a b c` | [목표 2](#목표-2-최소-힙이-만료-시간-관리에-맞는-이유) |
| 옛 만료 정보가 다른 데이터를 지우지 않음 | `_match`, `Record.expiry_id` | `GET k "new" · TTL k (integer) -1` | [경계 기록 4](docs/verification-expire.md#4-오래된-만료-정보가-다른-데이터를-지우지-않음) |
| 만료 키 정리 시점과 방식, 선택한 이유 | `remove_expired`, `_cancel_expiry` | 만료 확인 0.46 → 0.43마이크로초(키 1,000 → 100만) | [정리 방식과 이유](#만료된-키를-정리하는-방식과-선택한-이유) |
| 만료된 키는 없는 키로 취급(경계 표) | `execute` | `EXPIRE 키 60` → `(integer) 0`, `TTL 키` → `(integer) -2` | [목표 4](#목표-4-만료와-사용-순서가-맞물릴-때의-경계-규칙) |
| 사용 순서 갱신은 `SET`과 성공한 `GET`만 | `store.py`의 `put`, `get` | 비워지는 순서가 `SET`, `GET`만 `b c a` | [목표 4](#목표-4-만료와-사용-순서가-맞물릴-때의-경계-규칙) |
| 덮어쓰면 만료 해제 | `put` | `SET city busan` 뒤 `TTL city` → `(integer) -1` | [경계 기록 2](docs/verification-expire.md#2-기존-키의-값을-덮어쓰면-만료가-해제됨) |
| `DEL`이 데이터, 만료, 사용 순서에 반영 | `_remove` | `DEL a` 뒤 `TTL a` -2, 다시 저장하면 -1 | [경계 기록 5](docs/verification-expire.md#5-del은-데이터-만료-정보-사용-순서에-모두-반영) |
| 상한 유지와 제거 수 일치 | `check_limit.py` | `확인 시점 사용량 18 (상한 이하)`, 직접 센 9605 = `evicted_keys 9605` | [상한 기록](docs/verification-limit.md) |
| 결과 예시 6화면 | 전체 | 1~4, 6은 글자까지 같음. 5는 `KEYS` 두 줄의 순서만 다름 | [실행 기록](docs/run.md) |
| 기존 `main.py`에 추가, 새 진입점 없음 | `main.py`의 `run` | `python3 main.py` | [실행 방법](#실행-방법) |
| 자료구조 모듈 재사용, 수정 없음 | `linked_list.py`, `hash_map.py`, `min_heap.py` | `Files - and hash_map.py are identical` | [경계 기록 10](docs/verification-expire.md#10-자료구조-모듈을-수정하지-않았음) |
| `dict`, `set`, `collections`, `hash()`, 키 조회의 `in`·`index`·`count` 미사용 | 모든 `.py` | `금지 기능 합계 0건` | [제약 사항 확인](#제약-사항-확인) |
| 새 핵심 클래스와 함수의 설명 | `store.py`, `eviction.py`, `record.py`, `main.py` | docstring(함수 첫 줄의 설명 문자열) | [파일 구조](#파일-구조) |
| Python 3.10 이상, 표준 라이브러리만, `time.monotonic()` | `Store.__init__` | Python 3.10.12에서 `Ran 54 tests`, `OK` | [실행 방법](#실행-방법) |
| 보너스: 비우는 기준 하나 더(LFU) | `eviction.py`의 `LfuPolicy` | 같은 명령에 LRU는 `home`, LFU는 `news`를 비움 | [보너스 과제](#보너스-과제) |

## 실행 방법

저장소 폴더에서 실행합니다. Windows에서는 `python3` 대신 `python`을 씁니다.

```bash
python3 main.py                # 저장소 실행 (exit 또는 quit으로 종료)
python3 check_limit.py         # 상한 유지 확인
python3 check_boundary.py      # 경계 규칙 확인 (만료를 기다려 몇 초 걸립니다)
python3 check_policy.py        # LRU와 LFU 비교
python3 check_scale.py         # 키 100만 개까지 시간 측정 (1~2분, 메모리 2GB 가까이)
python3 check_constraints.py   # 금지 기능 검사
python3 -m unittest            # 테스트
```

`check_*.py`는 확인용 도구이고 저장소의 진입점은 `main.py` 하나입니다.

```text
$ python3 -m unittest
......................................................
----------------------------------------------------------------------
Ran 54 tests in 6.705s

OK
```

## 실행 화면

결과 예시의 첫 화면입니다. `city`를 저장하면 8 + 10 + 9 = 27로 상한 20을 넘어, 가장 오래 쓰지 않은 `color`가 비워집니다.

```text
$ python3 main.py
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
```

같은 실행에서 사용량과 `TTL`의 세 가지 반환입니다.

```text
mini-redis> INFO memory
used_memory:19
maxmemory:20
evicted_keys:1
mini-redis> EXPIRE fruit 5
(integer) 1
mini-redis> TTL fruit
(integer) 5
mini-redis> TTL city
(integer) -1
mini-redis> TTL none
(integer) -2
```

남은 키 확인과 나머지 화면은 [실행 기록](docs/run.md)에 있습니다.

## 파일 구조

| 파일 | 내용 |
| --- | --- |
| `main.py` | 입력 반복, 명령 해석, 출력(5-1의 `main.py`에 명령 추가) |
| `store.py` | `Store`: 상한, 비우기, 만료 처리 |
| `eviction.py` | `LruPolicy`, `LfuPolicy`: 비울 키를 고르는 기준 |
| `record.py` | `Record`: 키 하나의 값, 크기, 만료, 순서 위치 |
| `linked_list.py`, `hash_map.py`, `min_heap.py` | 5-1의 자료구조(수정 없음) |
| `check_limit.py`, `check_boundary.py`, `check_policy.py`, `check_scale.py`, `check_constraints.py` | 확인 스크립트 |
| `tests/` | unittest(54개) |
| `docs/` | [실행 기록](docs/run.md), [상한 유지 확인](docs/verification-limit.md), [만료 경계 규칙 확인](docs/verification-expire.md), [보너스](docs/bonus.md) |

## 명령과 경계 규칙

| 명령 | 출력 | 만료된 키라면 | 사용 순서 갱신 |
| --- | --- | --- | --- |
| `SET key value` | `OK` 또는 OOM 오류 | 새 키처럼 저장 | O |
| `GET key` | `"value"` 또는 `(nil)` | `(nil)` | 조회 성공 시 O |
| `DEL key` | `(integer) 1` 또는 `0` | `(integer) 0` | X |
| `EXISTS key` | `(integer) 1` 또는 `0` | `(integer) 0` | X |
| `DBSIZE` | `(integer) N` | 제외 | X |
| `KEYS` | 번호 목록 또는 `(empty array)` | 제외 | X |
| `EXPIRE key seconds` | `(integer) 1` 또는 `0` | `(integer) 0` | X |
| `TTL key` | 남은 초, `-1`, `-2` | `(integer) -2` | X |
| `CONFIG SET maxmemory bytes` | `OK` 또는 정수 오류 | 해당 없음 | X |
| `INFO memory` | `used_memory`, `maxmemory`, `evicted_keys` | 제외 후 집계 | X |

확인용으로 `CONFIG GET`을, 보너스용으로 `CONFIG SET maxmemory-policy`를 더했습니다.

## 목표 1. 해시 맵과 이중 연결 리스트로 사용 순서를 한 번에 갱신

**뜻.** LRU(Least Recently Used)는 가장 오래 사용하지 않은 것부터 버리는 규칙입니다. 그러려면 키로 데이터를 찾는 일과, 방금 쓴 키를 "가장 최근" 자리로 옮기는 일이 모두 빨라야 합니다. 해시 맵은 첫째를 잘하고, 이중 연결 리스트(각 칸이 앞 칸과 뒤 칸을 아는 줄)는 둘째를 잘합니다. 핵심은 둘을 **서로 가리키게** 잇는 것입니다. 색인 카드에 책의 위치를 적어 두면 서가를 훑지 않아도 되는 것과 같습니다.

**코드에서.** 해시 맵의 값 자리에 `Record`를 담고, 레코드는 자기가 든 리스트 칸(`node`)을 기억합니다. 리스트 칸의 값은 다시 그 레코드입니다.

```text
HashMap "city"  ─▶ Record(city)  ◀─▶ 리스트 칸
HashMap "color" ─▶ Record(color) ◀─▶ 리스트 칸

리스트:  head(가장 최근) [city] ⇄ [color] tail(다음에 비울 키)
```

`GET` 한 번은 두 단계입니다.

1. `HashMap.get(key)`로 레코드를 찾습니다. 평균 O(1)입니다(O(1)은 키가 늘어도 일의 양이 그대로라는 뜻입니다).
2. `LruPolicy.touch`가 `move_to_front(record.node)`를 부릅니다. 앞뒤 칸을 서로 잇고 맨 앞에 붙이므로 고치는 연결의 수가 키 수와 상관없습니다. O(1)입니다.

비울 때는 `tail.value`가 곧 레코드라서 `record.key`로 해시 맵에서도 바로 지웁니다. 어느 쪽도 훑지 않습니다.

**실행 결과.** `color`를 조회한 뒤 상한을 넘기면, 먼저 저장한 `color` 대신 `fruit`이 비워집니다.

```text
mini-redis> GET color
"red"
mini-redis> SET city seoul
OK
mini-redis> KEYS
1. "color"
2. "city"
```

**측정.** `check_scale.py`에서 `GET`은 키 1,000개일 때 3.3, 100만 개일 때 6.4마이크로초(백만분의 1초)였습니다. 해시 맵 없이 리스트를 앞에서부터 찾아 옮기면 37.8에서 121,969.6마이크로초로 늘었습니다([전체 표](#키가-100만-개일-때)).

**선택한 이유: 다른 방법과 비교.**

| 방법 | 조회 | 순서 갱신 | 비울 키 찾기 |
| --- | --- | --- | --- |
| 해시 맵 + 이중 연결 리스트(선택) | 평균 O(1) | O(1) | O(1) |
| 리스트 하나 | O(n) | O(n) | O(1) |
| 해시 맵 + 마지막 사용 시각 | 평균 O(1) | O(1) | O(n), 전부 비교 |
| 해시 맵 + 사용 시각의 최소 힙 | 평균 O(1) | O(log n) | O(log n), 옛 항목 관리 필요 |
| 해시 맵 + 단일 연결 리스트 | 평균 O(1) | O(n), 앞 칸을 모름 | O(n), 끝의 앞 칸을 모름 |

**한계.** 평균 O(1)은 해시가 키를 고르게 흩을 때의 값입니다. 한 칸에 몰리면 O(n)입니다. 키마다 레코드와 칸 객체가 생겨 메모리를 많이 씁니다. 조회할 때마다 순서를 고치므로, 여러 요청을 동시에 처리하는 서버라면 조회에도 잠금이 필요합니다(이 과제는 동시성을 다루지 않습니다).

**설계를 바꾸면.** `Record.node`를 없애면 조회마다 리스트에서 칸을 찾아야 해서 O(n)입니다. `EXISTS`도 순서를 갱신하게 하려면 `contains`에 `touch` 한 줄을 더하면 되지만 경계 규칙 표와 달라집니다.

## 목표 2. 최소 힙이 만료 시간 관리에 맞는 이유

**뜻.** 최소 힙은 무엇을 넣든 우선순위가 가장 작은 것이 맨 위에 오는 구조입니다. 여기서 우선순위는 **만료 시각**이라서, 맨 위는 "가장 먼저 만료될 키"입니다.

**코드에서.** `store.py`의 `expire`가 `(만료 시각, (키, 번호))`를 `push`합니다. `remove_expired`는 `peek`으로 맨 위를 보고, 아직이면 바로 끝냅니다. 지났으면 `pop`하고 그 키를 지운 뒤 다시 맨 위를 봅니다.

**꺼내는 순서와의 연결.** `pop`은 언제나 남은 것 가운데 가장 이른 시각을 꺼냅니다. 그래서 **맨 위가 아직이면 그 아래는 볼 것도 없이 모두 아직입니다.** 명령마다 하는 일이 저장한 키 수가 아니라 그사이 만료된 키 수에 비례합니다. 번호표를 마감 시각 순서로 부르는 것과 같습니다.

**실행 결과.** `c`(3초), `a`(1초), `b`(2초) 순서로 만료를 걸고 1초쯤 간격으로 `KEYS`를 입력했습니다. 건 순서와 상관없이 `a`, `b`, `c`의 순서로 사라집니다.

```text
mini-redis> KEYS
1. "c"
2. "a"
3. "b"
mini-redis> KEYS
1. "c"
2. "b"
mini-redis> KEYS
1. "c"
mini-redis> KEYS
(empty array)
```

**측정.** 만료된 키가 없을 때 명령 앞에서 힙 맨 위를 보는 시간은 키 1,000개에서 0.46, 100만 개에서 0.43마이크로초였습니다. 모든 키를 훑는 방식이라면 37.7에서 216,538.9마이크로초입니다.

**선택한 이유: 다른 방법과 비교.**

| 방법 | 만료 걸기 | 명령마다 확인 |
| --- | --- | --- |
| 최소 힙(선택) | O(log n) | O(1), 만료된 것만 하나에 O(log n) |
| 모든 키 훑기 | O(1) | O(n) |
| 만료 시각 순으로 정렬한 배열 | O(n), 뒤 항목을 밀어야 함 | O(1) |
| 키마다 타이머 | O(1)~O(log n) | 동시 실행이 필요해 과제 범위 밖 |

**한계.** 힙은 맨 위만 빨리 압니다. 가운데 항목을 찾아 지우거나 시각을 바꿀 수 없어 옛 항목이 남고, 이를 번호로 구별하며 많아지면 새로 만듭니다([시간 복잡도](#시간-복잡도)). 많은 키가 한꺼번에 만료되면 그 수만큼 `pop`해야 합니다.

**설계를 바꾸면.** 최대 힙으로 바꾸면 맨 위가 가장 늦게 만료되는 키라 쓸모가 없습니다. 번호를 확인하지 않고 키 이름만 믿으면, 덮어써서 만료를 없앤 키가 옛 시각에 지워집니다. 시각을 `time.time()`(벽시계)으로 바꾸면 컴퓨터 시계를 고칠 때 만료가 앞당겨지거나 밀립니다.

## 목표 3. 상한을 넘었을 때 사용량을 갱신하고 비우는 흐름

**뜻.** `used_memory`는 저장된 키와 값의 UTF-8 바이트 합이고, `maxmemory`는 그 상한입니다. 새 값이 들어오면 상한 안에 들어올 때까지 정책이 고른 키를 지웁니다.

**코드에서.** `SET`은 `execute` → `store.py`의 `put`으로 갑니다.

1. 새 레코드를 만들고 크기(키 바이트 + 값 바이트)를 잽니다.
2. 크기가 상한보다 크면 아무것도 바꾸지 않고 OOM 오류를 냅니다.
3. 같은 키가 있으면 옛 레코드를 지웁니다(옛 크기를 빼고 만료를 해제).
4. `_make_room(새 크기)`: `used_memory + 새 크기 > maxmemory`인 동안 `victim()`을 골라 `_remove`하고 `evicted_keys`를 1 늘립니다.
5. 새 레코드를 해시 맵과 사용 순서 맨 앞에 넣고 `used_memory`에 더합니다.

`CONFIG SET maxmemory`는 상한을 바꾼 뒤 같은 4번 반복(`_make_room(0)`)을 씁니다.

**숫자로 따라가기.** 상한 20, `color red`(8바이트)와 `fruit apple`(10)로 사용량이 18인 상태에서 `color`를 조회하고 `SET city seoul-korea`(15)를 넣었습니다.

```text
mini-redis> GET color
"red"
mini-redis> SET city seoul-korea
OK
mini-redis> INFO memory
used_memory:15
maxmemory:20
evicted_keys:2
mini-redis> KEYS
1. "city"
```

| 단계 | 계산 | 비운 키 | 사용량 | 제거 수 |
| --- | --- | --- | --- | --- |
| OOM 검사 | 15 ≤ 20, 통과 | | 18 | 0 |
| 비우기 1 | 18 + 15 = 33 > 20 | `fruit` | 8 | 1 |
| 비우기 2 | 8 + 15 = 23 > 20 | `color` | 0 | 2 |
| 저장 | 0 + 15 ≤ 20 | | 15 | 2 |

**선택한 이유: 순서.**

- OOM 검사를 가장 먼저 합니다. 어차피 못 넣을 값 때문에 다른 키를 비우지 않고, 원래 값도 남습니다.
- 옛 레코드를 먼저 지웁니다. 덮어쓰는 키가 차지하던 자리를 셈에 넣지 않으면, 자리가 있는데도 다른 키를 비웁니다.
- 자리를 만든 뒤 넣습니다. 사용량이 잠깐도 상한을 넘지 않고, 방금 저장한 키가 비울 대상으로 뽑히지 않습니다.

**다른 방법과 한계.** 먼저 넣고 넘치면 비우는 방법은 잠깐 상한을 넘고, LFU에서는 새 키가 바로 뽑힐 수 있습니다. 한 번에 상한의 90%까지 비우는 방법은 다음 저장이 덜 바쁘지만 필요보다 많이 버립니다. 지금 방식에서는 큰 값 하나가 작은 키 여러 개를 한꺼번에 비울 수 있고, `used_memory`는 실제 메모리보다 훨씬 작습니다(키 10만 개에서 68배 차이).

**설계를 바꾸면.** 상한을 바이트가 아니라 키 개수로 바꾸려면 `_make_room`과 OOM 검사의 조건을 바꾸면 됩니다. 넣은 뒤에 비우는 순서로 바꾸면 방금 저장한 키를 대상에서 빼는 검사가 따로 필요합니다.

## 목표 4. 만료와 사용 순서가 맞물릴 때의 경계 규칙

**규칙.** 만료를 먼저 처리하고, 그다음 명령을 실행하며, 사용 순서는 `SET`과 성공한 `GET`만 바꿉니다.

**코드에서.** `main.py`의 `execute` 첫 줄이 `store.remove_expired()`입니다. 그 뒤의 명령에게 만료된 키는 이미 없는 키입니다. `store.py`에서 순서를 건드리는 함수는 `get`(`touch`)과 `put`(`add`)뿐입니다. 시계는 명령마다 한 번만 읽어, 한 명령 안에서 키가 살았다가 죽지 않습니다.

**실행 결과.** `check_boundary.py`가 명령마다 만료된 키의 결과와, 실행 뒤 비워지는 순서를 확인했습니다(`a b c`로 저장, `a`에 실행). 읽는 법은 [경계 기록 7](docs/verification-expire.md#7-명령별-경계-규칙)에 있습니다.

```text
명령 | 만료된 k에 실행한 결과 | a에 실행한 뒤 비워지는 순서 | 사용 순서 갱신
SET 키 9 | OK | b c a | O
GET 키 | (nil) | b c a | O
DEL 키 | (integer) 0 | b c | X
EXISTS 키 | (integer) 0 | a b c | X
DBSIZE | (integer) 0 | a b c | X
KEYS | (empty array) | a b c | X
EXPIRE 키 60 | (integer) 0 | a b c | X
TTL 키 | (integer) -2 | a b c | X
CONFIG SET maxmemory 100 | OK | a b c | X
INFO memory | used_memory:0 maxmemory:0 evicted_keys:0 | a b c | X
```

**두 규칙이 겹치는 상황.** 상한 6바이트에 세 쌍이 가득 찬 상태에서 `c`만 만료시켰습니다(1.5초 대기). 이어서 `b`에 100초 만료를 걸고 하나를 더 저장했습니다.

```text
mini-redis> EXPIRE c 1
(integer) 1
mini-redis> SET d 1
OK
mini-redis> KEYS
1. "d"
2. "a"
3. "b"
mini-redis> INFO memory
used_memory:6
maxmemory:6
evicted_keys:0
mini-redis> EXPIRE b 100
(integer) 1
mini-redis> SET e 1
OK
mini-redis> KEYS
1. "e"
2. "d"
3. "b"
mini-redis> INFO memory
used_memory:6
maxmemory:6
evicted_keys:1
```

| 겹치는 상황 | 결과 |
| --- | --- |
| 만료된 키가 있는데 새 저장으로 상한 초과 | 만료된 키를 먼저 치웁니다. `evicted_keys`에 넣지 않습니다(`d` 저장 뒤 0) |
| 만료가 걸린 키와 비우기 | 남은 시간은 보지 않고 사용 순서만 봅니다(`b`가 아니라 `a`를 비움) |
| 만료된 키에 `GET` | `(nil)`. 되살리거나 순서를 옮기지 않습니다 |
| 만료된 키에 `SET` | 새 키입니다. 만료가 없고 LFU 사용 횟수도 새로 셉니다 |
| `SET`이 OOM | 값, 만료, 순서 모두 그대로입니다([실행 기록 4](docs/run.md#4-oom-새-키와-기존-키-덮어쓰기)) |
| 비워진 키의 힙 항목 | 남아 있어도 같은 이름의 새 키를 지우지 않습니다([경계 기록 4](docs/verification-expire.md#4-오래된-만료-정보가-다른-데이터를-지우지-않음)) |

**선택한 이유.** 만료를 나중에 처리하면 죽은 키를 두고 산 키를 비울 수 있습니다. 들여다보는 명령(`EXISTS`, `TTL`, `KEYS`)이 순서를 바꾸면, 상태를 확인하는 것만으로 다음에 지워질 키가 달라집니다.

**설계를 바꾸면.** `EXPIRE`도 순서를 갱신하게 하면, 만료를 연장하기만 한 로그인 키가 더 오래 남습니다. 만료가 가까운 키부터 비우는 기준(Redis의 `volatile-ttl`)은 힙 맨 위를 비울 대상으로 쓰면 되지만, 만료가 없는 키는 따로 다뤄야 합니다.

## 만료된 키를 정리하는 방식과 선택한 이유

**방식.** 모든 명령을 실행하기 직전에, 힙 맨 위부터 만료 시각이 지난 키를 **전부** 바로 지웁니다. 타이머나 별도 스레드는 없습니다. 만료를 바꾸거나 키를 지워 생긴 옛 힙 항목은 그 자리에서 지우지 않고, 맨 위에 올라왔을 때 버리거나 힙을 새로 만들 때 버립니다.

**이유.**

- `DBSIZE`, `KEYS`, `INFO memory`는 만료된 키를 빼야 합니다. 접근한 키만 검사하면 이 셋이 죽은 키를 셉니다.
- 죽은 키가 자리를 차지해 산 키가 대신 비워지는 일이 없습니다.
- 만료된 것이 없으면 맨 위 하나만 보므로 거의 공짜입니다.
- 각 명령은 만료를 따로 검사하지 않아, 빠뜨릴 곳이 없습니다.
- 5-1의 `MinHeap`에는 가운데 삭제가 없고 모듈은 고치지 않으므로, 옛 항목은 번호로 구별합니다.

**대가.** 많은 키가 한꺼번에 만료되면 그다음 명령 하나가 그만큼 오래 걸립니다(100만 개에서 9.2초). 다음 명령이 없으면 만료된 데이터가 메모리에 남아 있습니다. 다른 방법과의 비교는 [경계 기록 3](docs/verification-expire.md#3-만료된-키를-정리하는-시점과-방식-선택한-이유)에 있습니다.

## 시간 복잡도

n은 저장한 키 수, k는 이번에 비운 키 수, m은 그사이 만료된 키 수입니다. 키를 해시하는 시간은 키 길이에 비례합니다.

| 명령 | 보통 | 가끔 드는 비용 |
| --- | --- | --- |
| `GET`, `EXISTS`, `TTL`, `DBSIZE`, `INFO memory` | 평균 O(1) | |
| `SET` | 평균 O(1 + k) | 해시 맵 확장 O(n), 힙 재구성 O(n log n) |
| `DEL` | 평균 O(1) | 힙 재구성 O(n log n) |
| `EXPIRE` | O(log n) | 힙 재구성 O(n log n) |
| `CONFIG SET maxmemory` | O(k) | 힙 재구성 O(n log n) |
| `KEYS` | O(n) | |
| 명령 앞의 만료 처리 | O(1), 만료가 있으면 O(m log n) | 힙 재구성 O(n log n) |

**힙 재구성.** 만료를 없애는 일(`DEL`, `EXPIRE` 다시 걸기, 덮어쓰기, 비우기, 만료)은 모두 `_cancel_expiry`를 지납니다. 힙의 항목이 유효한 항목의 2배를 넘고 16개도 넘으면 `_rebuild_heap`이 유효한 것만 새 힙으로 옮깁니다. h개를 모두 꺼내므로 O(h log h)이고, **그 명령 하나는 실제로 느립니다**(100만 개에서 한 번의 `EXPIRE`가 12.5초).

**그래도 평균으로는 작은 이유(분할 상환 분석: 드문 큰 비용을 그 전의 많은 작업에 나눠 계산하는 방법).** 재구성하는 순간에는 h개 가운데 절반 넘게가 옛 항목입니다. 옛 항목은 지난 재구성 뒤의 취소 한 번에 하나씩만 생깁니다. 따라서 그사이에 취소가 h/2번 넘게 있었습니다. O(h log h)를 h/2번에 나누면 취소 한 번에 O(log n)입니다.

이 계산은 키마다 유효한 힙 항목이 하나여야 맞습니다. 그래서 항목마다 번호를 붙였습니다. 키와 시각만 비교하면 같은 시각을 두 번 건 항목이 둘 다 유효해 보여, 새로 만들어도 줄지 않고 `DEL`마다 다시 만들 수 있습니다.

## 키가 100만 개일 때

`check_scale.py`의 결과입니다. 단위는 마이크로초이고, 평균 시간은 키가 1,000배가 되어도 크게 늘지 않습니다.

```text
한 번의 평균 시간(마이크로초)
키 수 | GET | 비교: 리스트를 훑어 찾기 | 하나 비우고 SET | 만료 확인(힙 맨 위) | 비교: 모든 키 훑기
1,000 | 3.3 | 37.8 | 10.9 | 0.46 | 37.7
10,000 | 5.1 | 593.1 | 12.8 | 0.48 | 944.1
100,000 | 6.0 | 14,532.6 | 11.8 | 0.46 | 29,156.1
1,000,000 | 6.4 | 121,969.6 | 12.3 | 0.43 | 216,538.9
```

평균에 가려지는 긴 멈춤도 있습니다.

```text
키 1,000,000개
  SET: 전체 10.74초, 가장 오래 걸린 한 번 1837.0ms (786,433번째)
  EXPIRE: 전체 5.21초, 가장 오래 걸린 한 번 1.6ms (244,498번째)
  EXPIRE 다시 걸기: 전체 18.10초, 가장 오래 걸린 한 번 12528.0ms (1,000,000번째)
  1,000,000개가 모두 만료된 뒤 첫 DBSIZE: 전체 9.20초, 가장 오래 걸린 한 번 9195.6ms (1번째)
```

```text
키 100,000개: used_memory 2,000,000바이트, 실제로 쓴 메모리 136,393,420바이트 (68배)
```

| 멈춤 | 원인 | 줄이는 방법 |
| --- | --- | --- |
| `SET` 1.8초(786,433번째) | 5-1 해시 맵이 버킷을 두 배로 늘리며 모든 키를 옮김 | 조금씩 나눠 옮기기 |
| `EXPIRE` 12.5초(1,000,000번째) | 힙 재구성 | 조금씩 나눠 옮기기, 항목을 바로 고칠 수 있는 힙 |
| 모두 만료된 뒤 `DBSIZE` 9.2초 | 한 명령이 100만 개를 지움 | 명령마다 지우는 수를 제한하고 개수는 따로 관리 |

`used_memory`는 키와 값만 세므로, 상한을 정할 때 실제 메모리는 그 수십 배가 든다는 점을 계산해야 합니다. 이 스크립트 전체는 메모리를 최대 약 1.8GB 썼습니다.

## 실제 Redis와 다른 점

Redis 6.0.16을 별도 컨테이너에 설치해 실행했습니다.

```text
$ redis-cli TTL color
(integer) 4
$ redis-cli PTTL color
(integer) 4291
$ redis-cli CONFIG GET maxmemory-policy
1) "maxmemory-policy"
2) "noeviction"
$ redis-cli INFO memory | grep -E "^(used_memory|maxmemory):"
used_memory:871680
maxmemory:0
$ redis-cli CONFIG SET maxmemory 20
OK
$ redis-cli SET fruit apple
(error) OOM command not allowed when used memory > 'maxmemory'.
```

이 저장소는 같은 상황(만료 5초, 0.7초 뒤)에서 `5`를 냅니다.

```text
mini-redis> EXPIRE color 5
(integer) 1
mini-redis> TTL color
(integer) 5
```

| 항목 | 이 저장소(과제 규칙) | 실제 Redis |
| --- | --- | --- |
| `TTL`의 초 계산 | 올림: 5 | 반올림: 4 (위 `PTTL` 4291밀리초) |
| `used_memory` | 키와 값의 바이트만: 8 | 내부 구조까지 포함: 키 1개에 871680 |
| 기본 비우기 정책 | 항상 비움(LRU 또는 LFU) | `noeviction`, 비우지 않고 쓰기를 거절 |
| OOM 문구 | `used_memory`, 마침표 없음 | `used memory`, 마침표 있음 |
| LRU, LFU | 정확하게 고름 | 일부 키를 뽑아 그중에서 고르는 근사 |
| 만료 삭제 | 최소 힙, 명령 전에 전부 | 접근할 때 확인 + 주기적으로 무작위 검사 |

마지막 두 줄은 위 실행이 아니라 Redis의 알려진 동작 방식입니다. 정확한 LRU는 조회마다 리스트를 고치고 칸 객체를 들고 있어야 해서, Redis는 메모리를 아끼는 근사를 씁니다.

## 제약 사항 확인

`check_constraints.py`는 모든 `.py` 파일의 구문 구조를 읽어 금지 기능을 찾습니다. 검사기가 놓치지 않는지 보려고, 일부러 어긴 12줄을 먼저 찾아냅니다. `grep`에서 이 파일을 뺀 이유는 그 12줄이 문자열로 들어 있기 때문입니다.

```text
$ python3 check_constraints.py
검사기 확인: 일부러 어긴 12줄에서 찾은 것 12건
  1행 collections 모듈, 2행 heapq 모듈, 3행 dict 리터럴, 4행 set 리터럴, 5행 dict 이름, 6행 hash 이름, 7행 in 비교, 8행 index 메서드, 9행 버킷 배열의 메서드, 10행 버킷 배열 직접 반복, 11행 버킷 배열 자르기, 12행 dict 리터럴
```

(파일마다 `0건`이 이어지고, 마지막은 다음과 같습니다.)

```text
금지 기능 합계 0건
$ grep -rnE "\b(dict|set|frozenset|hash)\(|\{\}|collections|heapq" --include="*.py" --exclude=check_constraints.py . ; echo "grep 종료 코드 $?"
grep 종료 코드 1
```

- 해시 맵의 버킷 배열은 번호 접근, 길이 확인, 새 배열로 교체만 합니다(5-1 코드 그대로).
- 사용 순서는 직접 만든 `LinkedList`로만 관리합니다. `eviction.py`의 `list`는 LFU의 횟수별 리스트를 번호로 고르는 배열입니다.
- 네트워크, 저장 파일(영속성), 동시성 처리는 없습니다.

## 보너스 과제

`CONFIG SET maxmemory-policy allkeys-lfu`로 사용 빈도 기준(LFU, 가장 적게 사용한 키부터)을 고릅니다. 비우는 반복 `_make_room`은 그대로이고, 다음에 비울 키를 알려 주는 `victim()`만 다릅니다.

```text
$ python3 check_policy.py
[같은 키 묶음, 같은 명령] 상한 15 (한 쌍 5바이트, 세 쌍까지)
SET home 1 / SET news 1 / SET memo 1 / GET home / GET home / GET home / GET news / GET memo / SET mail 1
allkeys-lru: 비운 키 home · 남은 키 news memo mail
allkeys-lfu: 비운 키 news · 남은 키 home memo mail

[한 번만 읽는 키가 섞일 때] 상한 25쌍, 인기 키 20개를 2000번 조회, 한 번만 읽는 키 2000개
allkeys-lru: 인기 키 적중 1032 / 2000
allkeys-lfu: 인기 키 적중 1947 / 2000

[인기가 바뀔 때] 상한 25쌍, 인기 키가 a 20개에서 b 20개로 바뀐 뒤의 2000번
allkeys-lru: b 키 적중 1980 / 2000 · 더는 읽지 않는 a 키가 차지한 자리 5개
allkeys-lfu: b 키 적중 491 / 2000 · 더는 읽지 않는 a 키가 차지한 자리 20개
```

한 번만 읽는 키가 섞이면 LFU가 낫고(1947 대 1032), 인기가 바뀌면 LRU가 낫습니다(1980 대 491). 설계, 비교, 한계는 [docs/bonus.md](docs/bonus.md)에 있습니다.
