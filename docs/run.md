# 실행 기록 (산출물 1)

`python3 main.py`에 명령을 한 줄씩 넣은 화면입니다. 상한, 사용량, 비우기, OOM, TTL의 세 가지 반환을 확인합니다. 상한 유지는 [상한 유지 확인 기록](verification-limit.md), 만료 규칙은 [만료와 비우기 경계 규칙 확인 기록](verification-expire.md)에 있습니다.

- 실행 환경: Docker 컨테이너 1대(Ubuntu 22.04.5, Python 3.10.12). 저장소를 새 폴더에 복사해 실행했습니다.
- 화면을 얻은 방법: 가상 터미널(pty)에 명령을 한 줄씩 보내, 프롬프트와 입력한 글자까지 그대로 저장했습니다.

## 1. 결과 예시 화면 1~4 (한 번의 실행)

과제의 첫 네 화면을 한 실행에서 이어서 입력했습니다. 예시에는 지워진 키만 나오므로, 남은 키를 확인하는 줄을 더했습니다.

### 1-1. 상한을 넘겼을 때의 비우기, 남은 키, OOM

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
mini-redis> KEYS
1. "fruit"
2. "city"
mini-redis> GET fruit
"apple"
mini-redis> GET city
"seoul"
mini-redis> EXISTS note
(integer) 0
```

- `color`(8바이트), `fruit`(10), `city`(9)를 더하면 27로 상한 20을 넘습니다. 가장 오래 쓰지 않은 `color`가 비워져 `GET color`가 `(nil)`입니다.
- 남은 키는 `fruit`과 `city`이고 둘 다 값이 그대로입니다.
- `note` 한 쌍은 37바이트로 상한보다 커서 OOM입니다. 저장되지 않았습니다(`EXISTS note`가 0).

### 1-2. 사용량, 상한, 제거 수

```text
mini-redis> INFO memory
used_memory:19
maxmemory:20
evicted_keys:1
```

사용량 19는 `fruit` 10 + `city` 9입니다. 제거 수 1은 `color`입니다. OOM으로 거절된 저장은 세지 않습니다.

### 1-3. 만료 시간의 세 가지 반환

```text
mini-redis> EXPIRE fruit 5
(integer) 1
mini-redis> TTL fruit
(integer) 5
mini-redis> TTL city
(integer) -1
mini-redis> TTL none
(integer) -2
```

| 반환 | 뜻 |
| --- | --- |
| `(integer) 5` | 남은 시간(초). 5초보다 조금 적게 남았지만 올림합니다 |
| `(integer) -1` | 키는 있고 만료 시간이 없음 |
| `(integer) -2` | 키가 없음 |

### 1-4. 덮어쓰기와 만료된 키

`GET fruit`부터는 5초를 기다린 뒤 입력했습니다.

```text
mini-redis> EXPIRE city 60
(integer) 1
mini-redis> SET city busan
OK
mini-redis> TTL city
(integer) -1
mini-redis> GET fruit
(nil)
mini-redis> GET city
"busan"
mini-redis> DBSIZE
(integer) 1
mini-redis> KEYS
1. "city"
mini-redis> INFO memory
used_memory:9
maxmemory:20
evicted_keys:1
mini-redis> exit
```

- `SET city busan`이 60초 만료를 해제해 `TTL city`가 `-1`입니다.
- `fruit`은 5초가 지나 `(nil)`입니다. `DBSIZE`, `KEYS`, `used_memory`에서도 빠졌습니다.
- `evicted_keys`는 1 그대로입니다. 만료로 지운 키는 세지 않습니다.

## 2. 결과 예시 화면 5 (조회한 키가 남음)

첫 화면과 같은 상한에 같은 두 키를 저장하고 `color`만 조회한 뒤 상한을 넘겼습니다.

```text
$ python3 main.py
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
1. "color"
2. "city"
mini-redis> GET color
"red"
mini-redis> GET city
"seoul"
mini-redis> GET fruit
(nil)
mini-redis> INFO memory
used_memory:17
maxmemory:20
evicted_keys:1
mini-redis> exit
```

조회하지 않은 `fruit`이 비워졌습니다. 예시 화면과 `KEYS`의 두 줄 순서만 다릅니다. `KEYS`는 저장한 순서가 아니라 5-1 해시 맵의 버킷 번호 순서로 나오기 때문입니다. 나머지 화면(1~4, 6)은 예시와 글자까지 같습니다.

## 3. 결과 예시 화면 6 (상한 유지 확인)

```text
$ python3 check_limit.py
상한 20
저장 시도 6건
비운 키 3건
제거 수 3
확인 시점 사용량 18 (상한 이하)
```

이어지는 출력과 분석은 [상한 유지 확인 기록](verification-limit.md)에 있습니다.

## 4. OOM: 새 키와 기존 키 덮어쓰기

상한 10바이트입니다. `k`에 만료 100초를 건 뒤 11바이트짜리 값으로 덮어쓰려 했습니다.

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 10
OK
mini-redis> SET x 1
OK
mini-redis> SET k hello
OK
mini-redis> EXPIRE k 100
(integer) 1
mini-redis> SET k 1234567890
(error) OOM command not allowed when used_memory > 'maxmemory'
mini-redis> SET new 1234567890
(error) OOM command not allowed when used_memory > 'maxmemory'
mini-redis> GET k
"hello"
mini-redis> TTL k
(integer) 100
mini-redis> EXISTS new
(integer) 0
mini-redis> EXISTS x
(integer) 1
mini-redis> INFO memory
used_memory:8
maxmemory:10
evicted_keys:0
mini-redis> SET k 123456789
OK
mini-redis> GET k
"123456789"
mini-redis> TTL k
(integer) -1
mini-redis> EXISTS x
(integer) 0
mini-redis> INFO memory
used_memory:10
maxmemory:10
evicted_keys:1
mini-redis> exit
```

- 기존 키 덮어쓰기가 실패해도 원래 값 `hello`와 만료 100초가 남습니다.
- 실패한 저장 때문에 다른 키를 비우지 않습니다(`x`가 있고 `evicted_keys:0`).
- 한 쌍이 정확히 10바이트인 `SET k 123456789`는 상한과 같으므로 저장됩니다. 자리를 만드느라 `x`를 비웠고, 덮어썼으므로 만료가 풀렸습니다.

## 5. 상한을 현재 사용량보다 낮추기

```text
$ python3 main.py
mini-redis> SET a 1111
OK
mini-redis> SET b 2222
OK
mini-redis> SET c 3333
OK
mini-redis> SET d 4444
OK
mini-redis> INFO memory
used_memory:20
maxmemory:0
evicted_keys:0
mini-redis> GET a
"1111"
mini-redis> CONFIG SET maxmemory 11
OK
mini-redis> INFO memory
used_memory:10
maxmemory:11
evicted_keys:2
mini-redis> KEYS
1. "d"
2. "a"
mini-redis> CONFIG SET maxmemory 1
OK
mini-redis> INFO memory
used_memory:0
maxmemory:1
evicted_keys:4
mini-redis> KEYS
(empty array)
mini-redis> exit
```

- 네 쌍(5바이트씩, 합 20) 가운데 `a`를 조회한 뒤 상한을 11로 낮췄습니다. 설정은 `OK`이고, 그 자리에서 가장 오래 쓰지 않은 `b`, `c`를 비웁니다.
- 상한이 한 쌍보다도 작으면(1) 모두 비웁니다.

## 6. 한글의 바이트 수

사용량은 글자 수가 아니라 UTF-8 바이트 수입니다. UTF-8은 글자를 바이트로 적는 방식이고, 영문과 숫자는 1바이트, 한글은 3바이트입니다.

```text
$ python3 main.py
mini-redis> SET ab cde
OK
mini-redis> INFO memory
used_memory:5
maxmemory:0
evicted_keys:0
mini-redis> SET 이름 서울
OK
mini-redis> INFO memory
used_memory:17
maxmemory:0
evicted_keys:0
mini-redis> CONFIG SET maxmemory 17
OK
mini-redis> SET 도시 부산
OK
mini-redis> KEYS
1. "도시"
mini-redis> INFO memory
used_memory:12
maxmemory:17
evicted_keys:2
mini-redis> SET 인사 안녕하세요
(error) OOM command not allowed when used_memory > 'maxmemory'
mini-redis> GET 도시
"부산"
mini-redis> INFO memory
used_memory:12
maxmemory:17
evicted_keys:2
mini-redis> exit
```

- `SET 이름 서울`은 네 글자지만 12바이트라 사용량이 5에서 17로 늘었습니다.
- `도시 부산`(12바이트)을 넣으려면 `ab`(5)를 비워도 24로 상한 17을 넘어 `이름`(12)까지 비웁니다.
- `인사 안녕하세요`는 일곱 글자, 21바이트라 OOM입니다.

## 7. 설정값과 인자의 오류

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 100
OK
mini-redis> CONFIG SET maxmemory -1
(error) ERR value is not an integer or out of range
mini-redis> CONFIG SET maxmemory abc
(error) ERR value is not an integer or out of range
mini-redis> CONFIG SET maxmemory 1.5
(error) ERR value is not an integer or out of range
mini-redis> CONFIG SET maxmemory 10mb
(error) ERR value is not an integer or out of range
mini-redis> CONFIG SET maxmemory
(error) ERR wrong number of arguments for 'CONFIG SET' command
mini-redis> INFO memory
used_memory:0
maxmemory:100
evicted_keys:0
mini-redis> SET k v
OK
mini-redis> EXPIRE k abc
(error) ERR value is not an integer or out of range
mini-redis> EXPIRE k
(error) ERR wrong number of arguments for 'EXPIRE' command
mini-redis> TTL k
(integer) -1
mini-redis> CONFIG SET maxmemory 0
OK
mini-redis> CONFIG GET maxmemory
1. "maxmemory"
2. "0"
mini-redis> exit
```

음수, 문자, 소수, `10mb`는 모두 정수가 아니거나 범위 밖이라 거절하고 상한은 100으로 남습니다. `0`은 무제한입니다. `CONFIG GET`은 지금 설정을 보려고 더한 명령입니다.

## 8. 상한을 0으로 바꾸기

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 8
OK
mini-redis> SET a 111
OK
mini-redis> SET b 222
OK
mini-redis> INFO memory
used_memory:8
maxmemory:8
evicted_keys:0
mini-redis> CONFIG SET maxmemory 7
OK
mini-redis> INFO memory
used_memory:4
maxmemory:7
evicted_keys:1
mini-redis> CONFIG SET maxmemory 0
OK
mini-redis> SET c 1234567890
OK
mini-redis> INFO memory
used_memory:15
maxmemory:0
evicted_keys:1
mini-redis> KEYS
1. "c"
2. "b"
mini-redis> exit
```

- 상한 8에 8바이트가 들어 있을 때는 비우지 않습니다. 상한과 같은 것은 넘은 것이 아닙니다.
- 7로 낮추면 필요한 것은 1바이트뿐이지만 키 단위로 지우므로 `a`(4바이트)가 비워집니다.
- 0으로 바꾸면 무제한이라 11바이트인 `c`도 저장되고 `evicted_keys`는 1 그대로입니다. 비워진 `a`는 돌아오지 않습니다.

## 9. SET의 세 경우: 기존 키, 만료된 키, 너무 큰 값

`EXPIRE k 1` 뒤 1.3초를 기다리고 다음 `SET`을 입력했습니다.

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 8
OK
mini-redis> SET x 1
OK
mini-redis> SET k old
OK
mini-redis> SET k newer
OK
mini-redis> INFO memory
used_memory:8
maxmemory:8
evicted_keys:0
mini-redis> EXPIRE k 1
(integer) 1
mini-redis> SET k 1234567890
(error) OOM command not allowed when used_memory > 'maxmemory'
mini-redis> GET k
(nil)
mini-redis> INFO memory
used_memory:2
maxmemory:8
evicted_keys:0
mini-redis> SET k v
OK
mini-redis> TTL k
(integer) -1
mini-redis> KEYS
1. "k"
2. "x"
mini-redis> exit
```

- `SET k newer`: 옛 `k`(4바이트)를 먼저 빼고 새 6바이트를 셈하므로 `x`를 비우지 않고 정확히 8이 됩니다.
- 만료된 `k`에 11바이트를 저장하면 OOM입니다. 옛 값은 이미 만료되어 `GET k`가 `(nil)`이고 사용량은 `x`의 2뿐입니다.
- 만료된 뒤의 `SET k v`는 새 키라서 `TTL k`가 `-1`입니다.

## 10. 실제 Redis와 비교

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

차이를 정리한 표는 [README](../README.md#실제-redis와-다른-점)에 있습니다.
