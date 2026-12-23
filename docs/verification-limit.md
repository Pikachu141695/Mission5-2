# 상한 유지 확인 기록 (산출물 2)

확인할 것은 두 가지입니다. 상한을 넘게 저장해도 사용량이 상한 이하인지, 그리고 `evicted_keys`가 실제로 지워진 키 수와 같은지입니다.

- 실행 환경: Docker 컨테이너 1대(Ubuntu 22.04.5, Python 3.10.12).
- 확인 방법: [check_limit.py](../check_limit.py)가 터미널과 같은 함수(`main.execute`)에 `SET`, `KEYS`, `EXISTS`, `INFO memory`를 보내고, 그 출력만으로 셉니다. 저장소 내부 값은 읽지 않습니다.

## 1. 실행 결과

```text
$ python3 --version
Python 3.10.12
$ python3 check_limit.py
상한 20
저장 시도 6건
비운 키 3건
제거 수 3
확인 시점 사용량 18 (상한 이하)

[저장할 때마다]
SET color red -> OK · 8바이트 · 비운 키: 없음 · 사용량 8
SET fruit apple -> OK · 10바이트 · 비운 키: 없음 · 사용량 18
SET city seoul -> OK · 9바이트 · 비운 키: color · 사용량 19
SET note memo -> OK · 8바이트 · 비운 키: fruit · 사용량 17
SET day mon -> OK · 6바이트 · 비운 키: city · 사용량 14
SET id 42 -> OK · 4바이트 · 비운 키: 없음 · 사용량 18

[저장한 키를 모두 조회]
GET color -> (nil)
GET fruit -> (nil)
GET city -> (nil)
GET note -> "memo"
GET day -> "mon"
GET id -> "42"

[무작위 저장 10000번, 키 500가지, 상한 1000]
상한보다 커서 거절된 저장(OOM) 82번
사용량이 상한을 넘은 횟수 0번, 가장 컸던 사용량 1000
INFO의 사용량과 직접 더한 값이 달랐던 횟수 0번
사라진 키를 직접 센 수 9605
evicted_keys 9605
```

## 2. 분석: 사용량은 상한 이하였는가

여섯 쌍의 크기는 차례로 8, 10, 9, 8, 6, 4바이트이고 모두 더하면 45바이트입니다. 상한 20에는 다 들어갈 수 없습니다.

| 저장 | 넣기 전 사용량 + 새 크기 | 비운 키 | 넣은 뒤 사용량 |
| --- | --- | --- | --- |
| `color red` | 0 + 8 = 8 | 없음 | 8 |
| `fruit apple` | 8 + 10 = 18 | 없음 | 18 |
| `city seoul` | 18 + 9 = 27 | `color` | 19 |
| `note memo` | 19 + 8 = 27 | `fruit` | 17 |
| `day mon` | 17 + 6 = 23 | `city` | 14 |
| `id 42` | 14 + 4 = 18 | 없음 | 18 |

- 모든 줄의 마지막 사용량이 20 이하입니다.
- 비운 순서 `color`, `fruit`, `city`는 저장한 순서와 같습니다. 중간에 조회가 없었기 때문입니다.
- 무작위 저장 10000번에서도 상한 1000을 넘은 적이 0번이고, 가장 컸던 값이 정확히 1000입니다.
- `INFO memory`의 사용량은 남은 키와 값의 바이트를 따로 더한 값과 10000번 모두 같았습니다. 덮어쓰기, 여러 키 비우기, 거절이 섞여도 어긋나지 않습니다.

사용량이 상한을 넘지 않는 이유는 `store.py`의 `put`이 **자리를 먼저 만들고 넣기** 때문입니다(`_make_room`을 부른 뒤 `_records.put`).

## 3. 분석: evicted_keys는 실제로 지워진 키 수와 같은가

- 여섯 쌍: 저장한 키를 모두 조회하면 `(nil)`이 3개(`color`, `fruit`, `city`)이고 제거 수도 3입니다.
- 무작위 10000번: 저장할 때마다 "바로 전에는 있었는데 지금 없는 키"를 직접 센 합이 9605, `evicted_keys`도 9605입니다.
- 상한보다 커서 거절된 저장 82번은 제거 수에 들어가지 않습니다. 지워진 키가 없기 때문입니다.
- 덮어쓰기는 키가 남아 있으므로 세지 않습니다.
- 만료로 지운 키도 세지 않습니다([경계 규칙 기록 8](verification-expire.md#8-만료와-비우기가-한-명령에서-겹칠-때)).

`evicted_keys`를 늘리는 곳은 `store.py`의 `_make_room` 한 곳뿐입니다. 만료, `DEL`, 덮어쓰기는 `_remove`만 부릅니다.

## 4. 한 번의 저장이 두 키를 비우는 경우

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 20
OK
mini-redis> SET color red
OK
mini-redis> SET fruit apple
OK
mini-redis> INFO memory
used_memory:18
maxmemory:20
evicted_keys:0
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
mini-redis> exit
```

| 순서 | 사용량 | 사용 순서(왼쪽이 다음에 비울 키) |
| --- | --- | --- |
| `SET fruit apple` 뒤 | 18 | `color`, `fruit` |
| `GET color` 뒤 | 18 | `fruit`, `color` |
| 새 크기 15, 18 + 15 = 33 > 20 → `fruit` 비움 | 8 | `color` |
| 8 + 15 = 23 > 20 → `color` 비움 | 0 | 없음 |
| 0 + 15 ≤ 20 → 저장 | 15 | `city` |

`evicted_keys:2`와 `KEYS`에 남은 `city` 하나가 맞습니다. 먼저 저장한 `color`보다 `fruit`이 먼저 비워진 것은 `GET color`가 순서를 바꿨기 때문입니다.

## 5. 상한을 낮췄을 때

[실행 기록 5](run.md#5-상한을-현재-사용량보다-낮추기)에서 네 키를 두고 상한을 11로 낮추면 `KEYS`에 `d`, `a` 두 개가 남고 `evicted_keys:2`입니다. 1로 낮추면 남은 둘도 비워 `evicted_keys:4`, 사용량 0입니다.
