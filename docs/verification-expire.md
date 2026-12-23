# 만료와 비우기 경계 규칙 확인 기록 (산출물 3)

만료 시간(TTL, 키가 살아 있는 남은 시간)을 건 키를 언제, 어떻게 지우는지와, 만료와 사용 순서가 겹칠 때의 동작을 확인합니다.

- 실행 환경: Docker 컨테이너 1대(Ubuntu 22.04.5, Python 3.10.12). 시간 기준은 `time.monotonic()`이라 실제로 기다려 확인했습니다.
- 화면을 얻은 방법: 가상 터미널(pty)에 명령을 한 줄씩 보내 그대로 저장했습니다. 기다린 곳은 각 절에 적었습니다.

## 1. 만료된 키를 조회하면 (nil)

만료 3초를 건 뒤 `TTL`을 0초, 0.5초, 1.5초, 2.5초, 3.5초 시점에 물었습니다.

```text
$ python3 main.py
mini-redis> SET session user1
OK
mini-redis> TTL session
(integer) -1
mini-redis> EXPIRE session 3
(integer) 1
mini-redis> TTL session
(integer) 3
mini-redis> TTL session
(integer) 3
mini-redis> TTL session
(integer) 2
mini-redis> TTL session
(integer) 1
mini-redis> TTL session
(integer) -2
mini-redis> GET session
(nil)
mini-redis> EXISTS session
(integer) 0
mini-redis> DEL session
(integer) 0
mini-redis> EXPIRE session 10
(integer) 0
mini-redis> DBSIZE
(integer) 0
mini-redis> KEYS
(empty array)
mini-redis> INFO memory
used_memory:0
maxmemory:0
evicted_keys:0
mini-redis> exit
```

| 지난 시간 | 실제 남은 시간 | `TTL` |
| --- | --- | --- |
| 0초 | 3초 조금 안 됨 | 3 |
| 0.5초 | 약 2.5초 | 3 |
| 1.5초 | 약 1.5초 | 2 |
| 2.5초 | 약 0.5초 | 1 |
| 3.5초 | 없음 | -2 |

- 남은 시간은 **올림**합니다. 0.5초만 남아도 `0`이 아니라 `1`입니다. `store.py`의 `ttl`이 밀리초 정수로 `(남은 밀리초 + 999) // 1000`을 계산합니다.
- 3초가 지난 뒤에는 `GET`이 `(nil)`이고, `EXISTS`, `DEL`, `EXPIRE`, `DBSIZE`, `KEYS`, `used_memory`에서도 없는 키입니다.

## 2. 기존 키의 값을 덮어쓰면 만료가 해제됨

`a`, `b`, `c`에 2초 만료를 건 뒤 각각 다르게 바꾸고, 3초를 기다린 뒤 조회했습니다. `a`는 값을 덮어썼습니다.

```text
$ python3 main.py
mini-redis> SET a old
OK
mini-redis> EXPIRE a 2
(integer) 1
mini-redis> SET a new
OK
mini-redis> TTL a
(integer) -1
mini-redis> SET b old
OK
mini-redis> EXPIRE b 2
(integer) 1
mini-redis> DEL b
(integer) 1
mini-redis> SET b new
OK
mini-redis> SET c old
OK
mini-redis> EXPIRE c 2
(integer) 1
mini-redis> EXPIRE c 100
(integer) 1
mini-redis> GET a
"new"
mini-redis> TTL a
(integer) -1
mini-redis> GET b
"new"
mini-redis> TTL b
(integer) -1
mini-redis> GET c
"old"
mini-redis> TTL c
(integer) 97
mini-redis> DBSIZE
(integer) 3
mini-redis> exit
```

`a`는 덮어쓴 직후 `TTL a`가 `-1`이고, 원래 만료 시각이 지난 뒤에도 `"new"`입니다. `put`이 옛 레코드를 통째로 지우고(`_remove`) 만료 없는 새 레코드를 넣기 때문입니다.

## 3. 만료된 키를 정리하는 시점과 방식, 선택한 이유

**정한 방식**

1. **시점: 모든 명령을 실행하기 직전.** `main.py`의 `execute`가 첫 줄에서 `store.remove_expired()`를 부릅니다. 잘못 입력한 명령도 포함합니다.
2. **범위: 그때까지 만료된 키 전부.** 힙의 맨 위를 보고, 만료 시각이 지났으면 꺼내 지우기를 반복합니다. 맨 위가 아직이면 멈춥니다.
3. **처리: 바로 완전히 지움.** `_remove`가 데이터, 사용 순서, 사용량, 만료 정보를 한꺼번에 지웁니다. `evicted_keys`는 늘리지 않습니다.
4. **힙에 남은 옛 항목: 그 자리에서 지우지 않음.** 맨 위에 올라왔을 때 버리고, 옛 항목이 유효한 항목보다 많아지면 힙을 새로 만듭니다.

타이머나 별도 스레드(동시에 도는 작업)는 없습니다. 명령이 들어오지 않는 동안에는 아무것도 하지 않습니다. 그동안 사용자가 볼 방법도 없으므로 결과는 달라지지 않습니다.

**선택한 이유**

- **개수와 사용량이 항상 맞아야 합니다.** 경계 규칙은 `DBSIZE`, `KEYS`, `INFO memory`에서 만료된 키를 빼라고 정합니다. 조회한 키 하나만 검사하는 방식으로는 이 세 명령이 죽은 키를 셀 수 있습니다. 그래서 명령 전에 전부 지웁니다.
- **살아 있는 키를 억울하게 비우지 않습니다.** 만료된 키가 자리를 차지한 채 `SET`이 상한을 넘으면, 아직 쓸 수 있는 키가 대신 비워집니다. 먼저 치우면 그 자리를 그대로 씁니다([8절](#8-만료와-비우기가-한-명령에서-겹칠-때)).
- **만료된 키가 없으면 거의 공짜입니다.** 힙의 맨 위 하나만 봅니다. 키가 1,000개일 때 0.46, 100만 개일 때 0.43마이크로초였습니다(`check_scale.py`, [README](../README.md#키가-100만-개일-때)).
- **명령 처리부가 단순해집니다.** `get`, `delete`, `ttl` 등은 만료를 따로 검사하지 않습니다. 검사를 빠뜨릴 곳이 없습니다.
- **옛 항목을 바로 지우지 않는 이유.** 5-1의 `MinHeap`에는 가운데 항목을 지우는 기능이 없고, 자료구조 모듈은 고치지 않기로 되어 있습니다. 대신 힙 항목마다 번호를 붙이고, 레코드에 적힌 번호(`expiry_id`)와 같을 때만 진짜로 봅니다.

**대가와 다른 방법**

| 방법 | 장점 | 택하지 않은 이유 |
| --- | --- | --- |
| 지금 방식(명령 전에 전부) | 개수, 사용량이 정확 | 많은 키가 한꺼번에 만료되면 그다음 명령 하나가 오래 걸립니다(100만 개에서 9.2초) |
| 접근할 때만 검사(lazy) | 명령마다 일이 일정 | `DBSIZE`, `KEYS`, `INFO`가 틀리고, 다시 읽지 않는 키가 계속 남습니다 |
| 명령마다 몇 개씩만 지움 | 긴 멈춤이 없음 | 아직 못 지운 만료 키를 `DBSIZE` 등에서 빼려면 결국 모두 확인해야 합니다 |
| 주기적으로 지우는 스레드 | 명령이 덜 느림 | 동시성 처리는 과제 범위 밖이고, 주기 사이에는 죽은 키가 남습니다 |

## 4. 오래된 만료 정보가 다른 데이터를 지우지 않음

힙에는 `(만료 시각, (키, 번호))`가 들어 있습니다. 만료를 바꾸거나 키를 지워도 옛 항목은 힙에 남으므로, 시각이 됐다고 키 이름만 보고 지우면 안 됩니다. [2절](#2-기존-키의-값을-덮어쓰면-만료가-해제됨)의 화면에서 3초 뒤의 결과입니다.

| 키 | 한 일 | 3초 뒤 |
| --- | --- | --- |
| `b` | `EXPIRE b 2` → `DEL b` → `SET b new` | `"new"`, `TTL` -1 |
| `c` | `EXPIRE c 2` → `EXPIRE c 100` | `"old"`, `TTL` 97 |

비우기로 지워진 뒤 다시 저장한 키까지 네 가지 경우를 [check_boundary.py](../check_boundary.py)로 확인했습니다. `힙 항목` 수는 옛 항목이 남았다가 버려지는 것을 보여 줍니다.

```text
[오래된 만료 정보: 1초 만료를 건 뒤 바꾸고 1.1초가 지났을 때]
SET k old → EXPIRE k 1 → EXPIRE k 100
  GET k "old" · TTL k (integer) 99 · 힙 항목 2개 → 1개
SET k old → EXPIRE k 1 → SET k new
  GET k "new" · TTL k (integer) -1 · 힙 항목 1개 → 0개
SET k old → EXPIRE k 1 → DEL k → SET k new
  GET k "new" · TTL k (integer) -1 · 힙 항목 1개 → 0개
CONFIG SET maxmemory 8 → SET k old → EXPIRE k 1 → SET other 123 → SET k new
  GET k "new" · TTL k (integer) -1 · 힙 항목 1개 → 0개
```

번호 확인이 꼭 필요한지 보려고, `_match`가 키 이름만 보도록 바꿔 둘째 경우를 실행했습니다. 바꾼 쪽은 새 값을 지웁니다.

```text
번호 확인: GET k → "new"
키 이름만: GET k → (nil)
```

같은 키의 만료를 만 번 다시 걸어도 힙은 17개를 넘지 않습니다.

```text
[같은 키에 EXPIRE 10000번]
힙 항목이 가장 많았을 때 17개 · TTL session (integer) 1800
```

## 5. DEL은 데이터, 만료 정보, 사용 순서에 모두 반영

```text
$ python3 main.py
mini-redis> SET a 1
OK
mini-redis> SET b 2
OK
mini-redis> SET c 3
OK
mini-redis> EXPIRE a 100
(integer) 1
mini-redis> INFO memory
used_memory:6
maxmemory:0
evicted_keys:0
mini-redis> DEL a
(integer) 1
mini-redis> GET a
(nil)
mini-redis> EXISTS a
(integer) 0
mini-redis> TTL a
(integer) -2
mini-redis> KEYS
1. "c"
2. "b"
mini-redis> INFO memory
used_memory:4
maxmemory:0
evicted_keys:0
mini-redis> DEL a
(integer) 0
mini-redis> SET a 9
OK
mini-redis> TTL a
(integer) -1
mini-redis> CONFIG SET maxmemory 4
OK
mini-redis> KEYS
1. "c"
2. "a"
mini-redis> exit
```

- 데이터: `GET a`가 `(nil)`, `KEYS`에 없고, `used_memory`가 6에서 4로 줄었습니다.
- 만료 정보: `TTL a`가 `-2`이고, 다시 `SET a 9` 하면 `-1`입니다. 옛 100초 만료가 따라오지 않습니다.
- 사용 순서: `a`는 원래 가장 오래된 키였습니다. 지운 뒤 다시 저장하니 가장 최근 키가 되어, 상한을 4로 낮추자 `a`가 아니라 `b`가 비워졌습니다.

## 6. EXPIRE의 0과 음수는 즉시 만료

```text
$ python3 main.py
mini-redis> SET k v
OK
mini-redis> EXPIRE k 0
(integer) 1
mini-redis> GET k
(nil)
mini-redis> TTL k
(integer) -2
mini-redis> EXPIRE k 0
(integer) 0
mini-redis> SET k v
OK
mini-redis> EXPIRE k -5
(integer) 1
mini-redis> EXISTS k
(integer) 0
mini-redis> DBSIZE
(integer) 0
mini-redis> INFO memory
used_memory:0
maxmemory:0
evicted_keys:0
mini-redis> exit
```

키가 있으면 그 자리에서 지우고 `(integer) 1`, 이미 없으면 `(integer) 0`입니다. 만료이므로 `evicted_keys`는 0입니다.

만료를 다시 거는 경우와 잘못된 초입니다. `TTL k`가 `3`으로 나온 뒤 1.5초, 오류 다음의 `TTL k` 뒤 2초를 기다렸습니다.

```text
$ python3 main.py
mini-redis> SET k v
OK
mini-redis> EXPIRE k 100
(integer) 1
mini-redis> EXPIRE k 3
(integer) 1
mini-redis> TTL k
(integer) 3
mini-redis> GET k
"v"
mini-redis> TTL k
(integer) 2
mini-redis> EXPIRE k 1.5
(error) ERR value is not an integer or out of range
mini-redis> TTL k
(integer) 2
mini-redis> TTL k
(integer) -2
mini-redis> EXPIRE k 0
(integer) 0
mini-redis> TTL k
(integer) -2
mini-redis> exit
```

- `EXPIRE`는 남은 시간에 더하지 않고 지금부터 새로 셉니다. 100초를 3초로 줄였고, 옛 100초 항목은 무시됩니다.
- `GET`은 만료를 늘리지 않습니다. 1.5초 뒤 `TTL k`가 `2`입니다.
- `1.5`처럼 정수가 아닌 초는 오류이고 원래 만료가 그대로 남습니다.

## 7. 명령별 경계 규칙

[check_boundary.py](../check_boundary.py)는 명령 10가지를 두 번씩 시험합니다. 첫째, 1초 만료가 지난 키 `k`에 그 명령을 **가장 먼저** 실행합니다. 둘째, `a`, `b`, `c`를 차례로 저장하고 `a`에 명령을 실행한 뒤, 상한을 1바이트씩 낮춰 어떤 순서로 비워지는지 봅니다. `b c a`면 `a`가 최근으로 옮겨진 것(O), `a b c`면 그대로(X)입니다. `DEL`은 `a`가 없어져 `b c`입니다.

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

과제의 경계 규칙 표와 모두 같습니다. 만료된 키에 `SET` 하면 `OK`이고 만료 없는 새 키가 됩니다.

## 8. 만료와 비우기가 한 명령에서 겹칠 때

상한 6바이트(2바이트짜리 세 쌍)입니다. `EXPIRE c 1` 뒤 1.5초를 기다리고 `SET d 1`을 입력했습니다.

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 6
OK
mini-redis> SET a 1
OK
mini-redis> SET b 1
OK
mini-redis> SET c 1
OK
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
mini-redis> exit
```

- `SET d 1`: 만료된 `c`를 먼저 치워 자리가 생겼습니다. 가장 오래된 `a`는 남고 `evicted_keys:0`입니다. `c`는 가장 **최근에** 저장한 키였습니다.
- `SET e 1`: 이번에는 만료된 키가 없어 비워야 합니다. `b`에 100초 만료가 걸려 있어도 고르는 기준은 사용 순서뿐이라, 가장 오래된 `a`가 비워집니다.
- `EXPIRE`는 사용 순서를 바꾸지 않으므로, 만료를 걸었다고 `b`가 최근 키가 되지 않습니다.

## 9. 만료 시각이 빠른 것부터 비워짐

`c`(3초), `a`(1초), `b`(2초)의 순서로 만료를 건 뒤, 1.3초, 2.3초, 3.3초 시점에 `KEYS`를 입력했습니다.

```text
$ python3 main.py
mini-redis> SET c 1
OK
mini-redis> EXPIRE c 3
(integer) 1
mini-redis> SET a 1
OK
mini-redis> EXPIRE a 1
(integer) 1
mini-redis> SET b 1
OK
mini-redis> EXPIRE b 2
(integer) 1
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
mini-redis> exit
```

넣은 순서는 `c`, `a`, `b`인데 사라지는 순서는 `a`, `b`, `c`입니다. 최소 힙의 맨 위에 만료 시각이 가장 이른 항목이 있기 때문입니다.

## 10. 자료구조 모듈을 수정하지 않았음

`linked_list.py`, `hash_map.py`, `min_heap.py`는 5-1의 커밋 `05f5c56`과 바이트까지 같습니다. GitHub의 원본을 내려받아 비교했습니다(Ubuntu 24.04.5에서 실행).

```text
$ for f in linked_list.py hash_map.py min_heap.py; do curl -sS https://raw.githubusercontent.com/Pikachu141695/Mission5-1/05f5c56/$f | diff -s - $f; done
Files - and linked_list.py are identical
Files - and hash_map.py are identical
Files - and min_heap.py are identical
$ sha256sum linked_list.py hash_map.py min_heap.py
376bf8c65479572566da40db562174a46e0d422a74047100d597d6d7196db34a  linked_list.py
5de7249139e1f904b0440afa98711d843eb5ce67fc8aa154a237b1dcbc49b2d2  hash_map.py
70a7f7490bcd2035338bead42e30267299d7d54f6b2ad10b7b5c1a08cff1749c  min_heap.py
$ for f in linked_list.py hash_map.py min_heap.py; do curl -sS https://raw.githubusercontent.com/Pikachu141695/Mission5-1/05f5c56/$f | sha256sum; done
376bf8c65479572566da40db562174a46e0d422a74047100d597d6d7196db34a  -
5de7249139e1f904b0440afa98711d843eb5ce67fc8aa154a237b1dcbc49b2d2  -
70a7f7490bcd2035338bead42e30267299d7d54f6b2ad10b7b5c1a08cff1749c  -
```

`diff`는 다른 줄이 있으면 보여 주는 명령이고, `sha256sum`은 파일 내용으로 만든 지문입니다. 모두 같으므로 결함을 고쳤다는 기록은 없습니다.
