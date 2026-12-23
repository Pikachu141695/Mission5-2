# 보너스: 비우는 기준 바꾸기 (LFU)

기본 기준은 LRU(가장 오래 사용하지 않은 키부터)입니다. 여기에 LFU(Least Frequently Used, 가장 적게 사용한 키부터)를 더했습니다.

```text
mini-redis> CONFIG SET maxmemory-policy allkeys-lfu
OK
```

## 1. 바꾼 것은 고르는 기준뿐

`store.py`의 비우기 반복은 두 정책이 함께 씁니다.

```python
    def _make_room(self, incoming: int) -> None:
        """incoming 바이트를 더해도 상한을 넘지 않을 때까지 정책이 고른 키를 비웁니다."""
        while self.maxmemory != 0 and self.used_memory + incoming > self.maxmemory:
            self._remove(self._policy.victim())
            self.evicted_keys += 1
```

`eviction.py`의 `LruPolicy`와 `LfuPolicy`는 같은 네 함수(`add`, `touch`, `remove`, `victim`)를 가집니다. `Store`는 어느 쪽인지 모릅니다. 상한 검사, OOM, `evicted_keys`, 만료 처리는 그대로입니다.

## 2. LFU의 설계

- **사용 횟수.** 저장과 성공한 조회를 1번으로 셉니다. `EXISTS`, `TTL`, `KEYS`는 세지 않습니다(LRU의 순서 갱신 규칙과 같습니다).
- **횟수별 리스트.** 1번, 2번, … 255번 묶음마다 이중 연결 리스트 하나입니다. `GET`은 레코드를 n번 리스트에서 빼 n+1번 리스트 앞에 넣습니다. O(1)입니다.
- **고르기.** 횟수가 가장 적은 묶음의 맨 뒤 키입니다. 횟수가 같으면 가장 오래 쓰지 않은 키가 됩니다. 묶음은 최대 255개라 키 수와 상관없는 O(1)입니다.
- **덮어쓰기**는 횟수를 이어 갑니다. `DEL`, 만료, 비우기로 지워지면 횟수도 사라집니다.
- **정책 전환**은 지금 비울 순서를 그대로 옮기고 횟수는 새로 셉니다. 키를 한 번씩 옮기므로 O(n)입니다.

다른 방법으로, 횟수를 최소 힙의 우선순위로 둘 수 있습니다. 조회마다 O(log n)이고 옛 항목이 쌓여 선택하지 않았습니다.

## 3. 같은 키 묶음에서 다르게 비우는 것

상한 15바이트(5바이트짜리 세 쌍)입니다. `home`, `news`, `memo`를 저장하고 `home`을 3번, `news`와 `memo`를 1번씩 조회한 뒤 `mail`을 저장했습니다. 첫 실행은 LRU, 둘째 실행은 LFU입니다.

```text
$ python3 main.py
mini-redis> CONFIG SET maxmemory 15
OK
mini-redis> SET home 1
OK
mini-redis> SET news 1
OK
mini-redis> SET memo 1
OK
mini-redis> GET home
"1"
mini-redis> GET home
"1"
mini-redis> GET home
"1"
mini-redis> GET news
"1"
mini-redis> GET memo
"1"
mini-redis> SET mail 1
OK
mini-redis> KEYS
1. "memo"
2. "news"
3. "mail"
mini-redis> CONFIG GET maxmemory-policy
1. "maxmemory-policy"
2. "allkeys-lru"
mini-redis> exit
$ python3 main.py
mini-redis> CONFIG SET maxmemory-policy allkeys-lfu
OK
mini-redis> CONFIG SET maxmemory 15
OK
mini-redis> SET home 1
OK
mini-redis> SET news 1
OK
mini-redis> SET memo 1
OK
mini-redis> GET home
"1"
mini-redis> GET home
"1"
mini-redis> GET home
"1"
mini-redis> GET news
"1"
mini-redis> GET memo
"1"
mini-redis> SET mail 1
OK
mini-redis> KEYS
1. "memo"
2. "home"
3. "mail"
mini-redis> CONFIG GET maxmemory-policy
1. "maxmemory-policy"
2. "allkeys-lfu"
mini-redis> CONFIG SET maxmemory-policy random
(error) ERR unknown command 'CONFIG SET maxmemory-policy random'
mini-redis> exit
```

| 정책 | 비운 키 | 이유 |
| --- | --- | --- |
| LRU | `home` | 세 번이나 읽었지만, 마지막으로 읽은 때가 가장 옛날입니다 |
| LFU | `news` | 사용 횟수가 2번(저장 1 + 조회 1)으로 가장 적고, 같은 2번인 `memo`보다 옛날입니다 |

## 4. 어느 상황에 어느 정책이 나은가

`check_policy.py`는 캐시처럼 씁니다. 읽어서 없으면(`(nil)`) 원본에서 가져왔다고 보고 저장합니다. 읽었을 때 있으면 **적중**입니다.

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

**LFU가 나은 경우: 한 번만 읽는 키가 많이 섞일 때.** 인기 키 20개 사이에 한 번만 읽는 키가 끼어들면, LRU는 방금 들어온 일회용 키를 남기고 인기 키를 밀어냅니다. 적중이 2000번 중 1032번입니다. LFU는 여러 번 읽힌 키를 지켜 1947번입니다. 예: 전체 목록을 한 번씩 훑는 작업이 섞인 서비스.

**LRU가 나은 경우: 인기가 바뀔 때.** `a` 키들이 인기였다가 `b` 키들로 옮겨 가면, LFU는 횟수가 높은 옛 `a` 키를 계속 붙듭니다. `b` 적중이 491번뿐이고 더는 읽지 않는 `a` 키가 25자리 중 20자리를 차지합니다. LRU는 1980번이고 남은 `a` 키는 5개입니다. 예: 최근 대화 조회, 로그인 세션처럼 지금 쓰는 것이 곧 다시 쓰이는 서비스.

## 5. LFU의 한계와 바꾼다면

- **옛 인기가 사라지지 않습니다.** 시간이 지나면 횟수를 줄이는(decay) 장치가 없습니다. 주기적으로 모든 횟수를 절반으로 줄이면 완화되지만, 전체를 한 번 훑는 O(n)이 듭니다. 실제 Redis의 LFU는 횟수를 확률적으로 늘리고 시간에 따라 줄입니다.
- **새 키가 불리합니다.** 막 들어온 키는 횟수가 1이라, 다음 저장 때 가장 먼저 비워질 수 있습니다.
- **255에서 멈춥니다.** 255번 읽힌 키와 100만 번 읽힌 키를 구별하지 못합니다.
- **만료 시간은 보지 않습니다.** 두 정책 모두 곧 만료될 키를 먼저 고르지 않습니다.

기준을 "먼저 저장한 것부터"(FIFO)로 바꾸려면 `touch`가 아무것도 하지 않는 정책을 만들면 됩니다. 조회가 쓰기를 일으키지 않아 가볍지만, 자주 읽는 키도 차례가 되면 비워집니다.
