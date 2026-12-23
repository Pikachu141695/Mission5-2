"""경계 상황을 하나씩 확인합니다. 시간은 시험용 시계로 보냅니다."""

import unittest

import main
from hash_map import HashMap
from tests.helpers import Session
from tests.test_random import valid_entries

INTEGER_ERROR = "(error) ERR value is not an integer or out of range"
OOM_ERROR = "(error) OOM command not allowed when used_memory > 'maxmemory'"


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.s = Session()
        self.do = self.s.do

    def assert_memory(self, used: int, limit: int, evicted: int) -> None:
        self.assertEqual(
            self.do("INFO memory"), f"used_memory:{used}\nmaxmemory:{limit}\nevicted_keys:{evicted}"
        )

    def assert_order(self, *expected: str) -> None:
        """먼저 비워지는 순서대로 키를 확인합니다. 리스트를 뒤에서 앞으로 읽습니다."""
        actual: list[str] = []
        for record in self.s.store._policy._order.iter_backward():
            actual.append(record.key)
        self.assertEqual(actual, list(expected))


class MemoryTest(StoreTest):
    def test_config_values(self) -> None:
        self.assertEqual(self.do("CONFIG GET maxmemory"), '1. "maxmemory"\n2. "0"')
        self.assertEqual(self.do("config set MaxMemory 20"), "OK")
        self.assertEqual(self.do("CONFIG GET maxmemory"), '1. "maxmemory"\n2. "20"')
        for bad in ["-1", "abc", "1.5", "1e3", "+5", "1_000", "１０", '""', "10mb", "-", "9223372036854775808", "9" * 5000]:
            self.assertEqual(self.do(f"CONFIG SET maxmemory {bad}"), INTEGER_ERROR, bad)
        self.assert_memory(0, 20, 0)  # 실패한 설정은 상한을 바꾸지 않습니다.
        self.assertEqual(self.do("CONFIG SET maxmemory 9223372036854775807"), "OK")

    def test_bytes_are_utf8(self) -> None:
        self.do("SET ab cde")
        self.assert_memory(5, 0, 0)
        self.do("SET 이름 서울")  # 한글 네 글자 x 3바이트
        self.assert_memory(17, 0, 0)
        self.do("SET 😀 é")  # 4 + 2
        self.assert_memory(23, 0, 0)

    def test_overwrite_changes_usage(self) -> None:
        self.do("SET k 12345")
        self.assert_memory(6, 0, 0)
        self.do("SET k 1")
        self.assert_memory(2, 0, 0)
        self.do("SET k 1234567")
        self.assert_memory(8, 0, 0)
        self.do("DEL k")
        self.assert_memory(0, 0, 0)

    def test_zero_is_unlimited(self) -> None:
        for i in range(100):
            self.do(f"SET key{i} {'x' * 100}")
        self.assertEqual(self.do("DBSIZE"), "(integer) 100")
        self.do("CONFIG SET maxmemory 210")
        self.assertEqual(self.do("DBSIZE"), "(integer) 2")
        self.do("CONFIG SET maxmemory 0")
        self.do(f"SET big {'x' * 1000}")
        self.assertEqual(self.do("DBSIZE"), "(integer) 3")

    def test_lower_limit_evicts_at_once(self) -> None:
        for name in ["a", "b", "c"]:
            self.do(f"SET {name} 1")
        self.assertEqual(self.do("CONFIG SET maxmemory 4"), "OK")
        self.assertEqual(self.do("GET a"), "(nil)")
        self.assert_memory(4, 4, 1)
        self.do("CONFIG SET maxmemory 1")  # 한 쌍도 들어가지 않는 상한이면 모두 비웁니다.
        self.assertEqual(self.do("KEYS"), "(empty array)")
        self.assert_memory(0, 1, 3)

    def test_exact_fit_and_one_byte_over(self) -> None:
        self.do("CONFIG SET maxmemory 10")
        self.assertEqual(self.do("SET key 1234567"), "OK")  # 정확히 10바이트
        self.assert_memory(10, 10, 0)
        self.assertEqual(self.do("SET key 12345678"), OOM_ERROR)  # 11바이트
        self.assertEqual(self.do("GET key"), '"1234567"')

    def test_oom_changes_nothing(self) -> None:
        self.do("CONFIG SET maxmemory 10")
        self.do("SET a 1")
        self.do("SET b 2")
        self.do("EXPIRE a 100")
        self.assertEqual(self.do("SET a 1234567890"), OOM_ERROR)
        self.assertEqual(self.do("SET new 1234567890"), OOM_ERROR)
        self.assertEqual(self.do("EXISTS new"), "(integer) 0")
        self.assertEqual(self.do("TTL a"), "(integer) 100")  # 만료도 그대로
        self.assert_order("a", "b")  # 사용 순서도 그대로
        self.assert_memory(4, 10, 0)  # 다른 키를 미리 비우지도 않습니다.
        self.assertEqual(self.do("GET a"), '"1"')

    def test_one_save_can_evict_many(self) -> None:
        self.do("CONFIG SET maxmemory 10")
        for name in ["a", "b", "c", "d", "e"]:
            self.do(f"SET {name} 1")
        self.do("SET f 1234567")  # 8바이트를 넣으려면 4개를 비워야 합니다.
        self.assert_order("e", "f")
        self.assert_memory(10, 10, 4)

    def test_growing_the_oldest_key_evicts_others(self) -> None:
        self.do("CONFIG SET maxmemory 10")
        self.do("SET a 1234")
        self.do("SET b 1234")
        self.do("SET a 123456")  # a가 가장 오래된 키였지만 지금 쓰는 키이므로 b를 비웁니다.
        self.assertEqual(self.do("GET a"), '"123456"')
        self.assertEqual(self.do("GET b"), "(nil)")
        self.assert_memory(7, 10, 1)

    def test_shrinking_a_key_does_not_evict(self) -> None:
        self.do("CONFIG SET maxmemory 10")
        self.do("SET a 1234")
        self.do("SET b 1234")
        self.do("SET a 1")
        self.assert_memory(7, 10, 0)

    def test_empty_key_and_value(self) -> None:
        self.do("CONFIG SET maxmemory 2")
        self.assertEqual(self.do('SET "" ""'), "OK")  # 0바이트
        self.do("SET a 1")
        self.assert_memory(2, 2, 0)
        self.do("SET b 1")
        self.assert_order("b")  # 오래된 순서대로 0바이트 키부터 비웁니다.
        self.assert_memory(2, 2, 2)


class OrderTest(StoreTest):
    def test_only_set_and_get_refresh(self) -> None:
        for name in ["a", "b", "c"]:
            self.do(f"SET {name} 1")
        for line in ["EXISTS a", "DBSIZE", "KEYS", "EXPIRE a 50", "TTL a", "INFO memory",
                     "CONFIG SET maxmemory 100", "CONFIG GET maxmemory", "GET none", "DEL none", "HELLO"]:
            self.do(line)
            self.assert_order("a", "b", "c")
        self.do("GET a")
        self.assert_order("b", "c", "a")
        self.do("GET c")  # 가운데 노드를 앞으로
        self.assert_order("b", "a", "c")
        self.do("GET c")  # 이미 맨 앞
        self.assert_order("b", "a", "c")
        self.do("SET b 2")
        self.assert_order("a", "c", "b")
        self.do("DEL c")
        self.assert_order("a", "b")

    def test_eviction_order_after_get(self) -> None:
        self.do("CONFIG SET maxmemory 6")
        for name in ["a", "b", "c"]:
            self.do(f"SET {name} 1")
        self.do("GET a")
        gone = []
        for name in ["d", "e", "f"]:
            self.do(f"SET {name} 1")
            for old in ["a", "b", "c"]:
                if self.do(f"EXISTS {old}") == "(integer) 0" and not has(gone, old):
                    gone.append(old)
        self.assertEqual(gone, ["b", "c", "a"])

    def test_collision_and_resize_keep_order(self) -> None:
        # 버킷 8개일 때 같은 번호로 모이는 키 7개. 일곱 번째에서 버킷이 16개가 됩니다.
        probe, names = HashMap(), []
        for i in range(500):
            if len(names) < 7 and probe.index_of(f"k{i}") == 3:
                names.append(f"k{i}")
        for name in names[:6]:
            self.do(f"SET {name} v")
        self.assertEqual(self.s.store._records.bucket_count, 8)
        self.do(f"GET {names[2]}")  # 체인 가운데 있는 키를 최근으로
        self.do(f"DEL {names[4]}")  # 체인 가운데 있는 키를 삭제
        self.do("SET x v")
        self.do(f"SET {names[6]} v")
        self.assertEqual(self.s.store._records.bucket_count, 16)
        self.assert_order(names[0], names[1], names[3], names[5], names[2], "x", names[6])
        # 확장 뒤에도 리스트의 순서대로 하나씩 비워집니다.
        used = self.s.store.used_memory
        for name in [names[0], names[1], names[3]]:
            self.assertEqual(self.do(f"EXISTS {name}"), "(integer) 1")
            used -= len(name) + 1
            self.do(f"CONFIG SET maxmemory {used}")
            self.assertEqual(self.do(f"EXISTS {name}"), "(integer) 0")
        self.assertEqual(self.do(f"GET {names[2]}"), '"v"')


class ExpiryTest(StoreTest):
    def test_returns(self) -> None:
        self.do("SET k v")
        self.assertEqual(self.do("TTL none"), "(integer) -2")
        self.assertEqual(self.do("TTL k"), "(integer) -1")
        self.assertEqual(self.do("EXPIRE none 5"), "(integer) 0")
        self.assertEqual(self.do("EXPIRE k 5"), "(integer) 1")
        self.assertEqual(self.do("TTL k"), "(integer) 5")
        for bad in ["abc", "1.5", "1_0", "9223372036854775808"]:
            self.assertEqual(self.do(f"EXPIRE k {bad}"), INTEGER_ERROR, bad)
        self.assertEqual(self.do("EXPIRE none abc"), INTEGER_ERROR)
        self.assertEqual(self.do("TTL k"), "(integer) 5")  # 실패한 EXPIRE는 아무것도 바꾸지 않습니다.

    def test_ttl_rounds_up(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 2")
        for wait, expected in [(0.0, 2), (0.5, 2), (0.5, 1), (0.75, 1), (0.125, 1)]:
            self.s.wait(wait)
            self.assertEqual(self.do("TTL k"), f"(integer) {expected}")
        self.s.wait(0.125)  # 정확히 2초
        self.assertEqual(self.do("TTL k"), "(integer) -2")

    def test_ttl_right_after_expire_is_exact(self) -> None:
        """시계가 전혀 흐르지 않아도 설정한 초가 그대로 나옵니다(소수 오차 없음)."""
        for step in range(3000):
            s = Session(start=step * 37.013)
            s.do("SET k v")
            seconds = 1 + step * 97
            s.do(f"EXPIRE k {seconds}")
            self.assertEqual(s.do("TTL k"), f"(integer) {seconds}")

    def test_huge_seconds(self) -> None:
        self.do("SET k v")
        self.assertEqual(self.do("EXPIRE k 9223372036854775807"), "(integer) 1")
        self.assertEqual(self.do("TTL k"), "(integer) 9223372036854775807")

    def test_expired_key_is_missing_for_every_command(self) -> None:
        cases = [
            ("SET k new", "OK"), ("GET k", "(nil)"), ("DEL k", "(integer) 0"), ("EXISTS k", "(integer) 0"),
            ("DBSIZE", "(integer) 0"), ("KEYS", "(empty array)"), ("EXPIRE k 10", "(integer) 0"),
            ("TTL k", "(integer) -2"), ("INFO memory", "used_memory:0\nmaxmemory:0\nevicted_keys:0"),
        ]
        for line, expected in cases:
            s = Session()
            s.do("SET k old")
            s.do("EXPIRE k 1")
            s.wait(1)
            self.assertEqual(s.do(line), expected, line)

    def test_zero_or_negative_deletes_now(self) -> None:
        for seconds in ["0", "-1", "-9223372036854775808"]:
            self.do("SET k v")
            self.assertEqual(self.do(f"EXPIRE k {seconds}"), "(integer) 1")
            self.assertEqual(self.do("GET k"), "(nil)")
            self.assertEqual(self.do(f"EXPIRE k {seconds}"), "(integer) 0")
        self.assert_memory(0, 0, 0)

    def test_overwrite_clears_expiry(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.do("SET k w")
        self.assertEqual(self.do("TTL k"), "(integer) -1")
        self.s.wait(10)
        self.assertEqual(self.do("GET k"), '"w"')

    def test_get_does_not_change_expiry(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.s.wait(3)
        self.do("GET k")
        self.assertEqual(self.do("TTL k"), "(integer) 2")


class StaleHeapTest(StoreTest):
    """힙에 남은 오래된 항목이 다른 데이터를 지우지 않는지 봅니다."""

    def test_longer_expire_wins(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.do("EXPIRE k 100")
        self.assertEqual(self.s.store.heap_size, 2)
        self.s.wait(50)
        self.assertEqual(self.do("GET k"), '"v"')
        self.assertEqual(self.do("TTL k"), "(integer) 50")
        self.assertEqual(self.s.store.heap_size, 1)  # 오래된 항목은 맨 위에 왔을 때 버려졌습니다.
        self.s.wait(50)
        self.assertEqual(self.do("GET k"), "(nil)")

    def test_shorter_expire_wins(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 100")
        self.do("EXPIRE k 5")
        self.s.wait(5)
        self.assertEqual(self.do("GET k"), "(nil)")
        self.do("SET k new")
        self.s.wait(95)  # 옛 항목(100초)의 시각
        self.assertEqual(self.do("GET k"), '"new"')

    def test_deleted_and_saved_again(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.do("DEL k")
        self.do("SET k new")
        self.s.wait(5)
        self.assertEqual(self.do("GET k"), '"new"')
        self.assertEqual(self.do("TTL k"), "(integer) -1")

    def test_evicted_and_saved_again(self) -> None:
        self.do("CONFIG SET maxmemory 4")
        self.do("SET a 1")
        self.do("EXPIRE a 5")
        self.do("SET b 1")
        self.do("SET c 1")  # a가 비워집니다. 힙에는 a의 항목이 남습니다.
        self.assert_memory(4, 4, 1)
        self.do("SET a 2")  # b가 비워집니다.
        self.s.wait(5)
        self.assertEqual(self.do("GET a"), '"2"')
        self.assert_memory(4, 4, 2)

    def test_same_time_twice(self) -> None:
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.do("EXPIRE k 10")
        self.do("EXPIRE k 5")
        self.s.wait(5)
        self.assertEqual(self.do("DBSIZE"), "(integer) 0")
        self.do("SET k new")
        self.s.wait(10)
        self.assertEqual(self.do("GET k"), '"new"')

    def test_one_valid_entry_per_key(self) -> None:
        """같은 시각을 다시 걸어도 힙에서 유효한 항목은 키마다 하나입니다."""
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.do("EXPIRE k 5")
        self.assertEqual(valid_entries(self.s.store), 1)

    def test_heap_does_not_grow_forever(self) -> None:
        self.do("SET session v")
        for _ in range(5000):
            self.do("EXPIRE session 1800")
            self.s.wait(0.01)
            self.assertLessEqual(self.s.store.heap_size, 17)
        for i in range(1000):  # 만료를 건 키를 모두 지워도 힙이 줄어듭니다.
            self.do(f"SET k{i} v")
            self.do(f"EXPIRE k{i} 1800")
        self.assertGreaterEqual(self.s.store.heap_size, 1001)  # 유효한 항목 1001개는 모두 있습니다.
        for i in range(1000):
            self.do(f"DEL k{i}")
        self.assertLessEqual(self.s.store.heap_size, 17)
        self.assertEqual(self.do("TTL session"), "(integer) 1800")


class TogetherTest(StoreTest):
    """만료와 비우기가 함께 일어나는 경우입니다."""

    def test_expired_goes_first_and_is_not_counted(self) -> None:
        self.do("CONFIG SET maxmemory 6")
        self.do("SET old 1")  # 4바이트, 가장 오래 쓰지 않은 키
        self.do("SET t 1")
        self.do("EXPIRE t 5")
        self.s.wait(5)
        self.do("SET n 1")  # t가 만료로 먼저 빠져서 자리가 생깁니다.
        self.assertEqual(self.do("EXISTS old"), "(integer) 1")
        self.assert_memory(6, 6, 0)

    def test_eviction_ignores_ttl(self) -> None:
        self.do("CONFIG SET maxmemory 4")
        self.do("SET a 1")
        self.do("SET b 1")
        self.do("EXPIRE b 1")
        self.do("SET c 1")  # 만료가 임박한 b가 아니라 가장 오래 쓰지 않은 a를 비웁니다.
        self.assertEqual(self.do("EXISTS a"), "(integer) 0")
        self.assertEqual(self.do("TTL b"), "(integer) 1")

    def test_expired_before_limit_change(self) -> None:
        self.do("SET a 1")
        self.do("SET b 1")
        self.do("EXPIRE a 5")
        self.s.wait(5)
        self.do("CONFIG SET maxmemory 2")
        self.assert_memory(2, 2, 0)

    def test_oom_on_expired_key(self) -> None:
        self.do("CONFIG SET maxmemory 10")
        self.do("SET k v")
        self.do("EXPIRE k 5")
        self.s.wait(5)
        self.assertEqual(self.do("SET k 1234567890"), OOM_ERROR)
        self.assertEqual(self.do("GET k"), "(nil)")  # 만료된 옛 값이 되살아나지 않습니다.

    def test_many_expire_at_once(self) -> None:
        for i in range(500):
            self.do(f"SET k{i} v")
            self.do(f"EXPIRE k{i} {i % 7 + 1}")
        self.s.wait(3)
        self.assertEqual(self.do("DBSIZE"), f"(integer) {count_later_than(3)}")
        self.s.wait(4)
        self.assert_memory(0, 0, 0)
        self.assertEqual(self.s.store.heap_size, 0)


class LfuTest(StoreTest):
    def setUp(self) -> None:
        super().setUp()
        self.do("CONFIG SET maxmemory-policy allkeys-lfu")

    def test_policy_command(self) -> None:
        self.assertEqual(self.do("CONFIG GET maxmemory-policy"), '1. "maxmemory-policy"\n2. "allkeys-lfu"')
        self.assertEqual(
            self.do("CONFIG SET maxmemory-policy random"),
            "(error) ERR unknown command 'CONFIG SET maxmemory-policy random'",
        )
        self.assertEqual(self.do("CONFIG SET maxmemory-policy ALLKEYS-LRU"), "OK")
        self.assertEqual(self.s.store.policy_name, "allkeys-lru")

    def test_least_used_goes_first(self) -> None:
        self.do("CONFIG SET maxmemory 6")
        for line in ["SET a 1", "SET b 1", "SET c 1", "GET a", "GET a", "GET b", "SET d 1"]:
            self.do(line)
        self.assertEqual(self.do("EXISTS c"), "(integer) 0")  # c는 1번, b는 2번, a는 3번
        self.do("GET d")
        self.do("GET d")
        self.do("SET e 1")
        self.assertEqual(self.do("EXISTS b"), "(integer) 0")

    def test_tie_goes_to_older(self) -> None:
        self.do("CONFIG SET maxmemory 6")
        for line in ["SET a 1", "SET b 1", "SET c 1", "GET b", "GET a", "GET c", "SET d 1"]:
            self.do(line)
        self.assertEqual(self.do("EXISTS b"), "(integer) 0")

    def test_new_key_is_not_its_own_victim(self) -> None:
        self.do("CONFIG SET maxmemory 4")
        for line in ["SET a 1", "SET b 1", "GET a", "GET b", "GET b"]:
            self.do(line)
        self.assertEqual(self.do("SET new-key-too-long 1"), OOM_ERROR)
        self.do("SET n 1")  # n은 1번뿐이지만 방금 저장한 키이므로 a가 비워집니다.
        self.assertEqual(self.do("GET n"), '"1"')
        self.assertEqual(self.do("EXISTS a"), "(integer) 0")

    def test_overwrite_keeps_uses(self) -> None:
        self.do("CONFIG SET maxmemory 4")
        for line in ["SET a 1", "SET a 2", "SET a 3", "SET b 1", "GET b", "SET c 1"]:
            self.do(line)
        self.assertEqual(self.do("EXISTS a"), "(integer) 1")  # 3번 저장한 a가 2번 쓴 b보다 많습니다.
        self.assertEqual(self.do("EXISTS b"), "(integer) 0")

    def test_uses_stop_at_255(self) -> None:
        self.do("SET a 1")
        self.do("SET b 1")
        for _ in range(300):
            self.do("GET a")
            self.do("GET b")
        self.assertEqual(self.s.store._find("a").uses, 255)
        self.do("GET a")
        self.do("CONFIG SET maxmemory 2")
        self.assertEqual(self.do("EXISTS a"), "(integer) 1")

    def test_switch_keeps_order(self) -> None:
        for line in ["SET a 1", "SET b 1", "SET c 1", "GET a", "GET a", "GET b", "EXPIRE a 100"]:
            self.do(line)
        self.do("CONFIG SET maxmemory-policy allkeys-lru")
        self.assert_order("c", "b", "a")
        self.do("GET c")
        self.do("CONFIG SET maxmemory-policy allkeys-lfu")
        self.do("CONFIG SET maxmemory 4")
        self.assertEqual(self.do("EXISTS b"), "(integer) 0")
        self.assertEqual(self.do("TTL a"), "(integer) 100")


class ErrorTest(StoreTest):
    def test_new_commands(self) -> None:
        for line, name in [
            ("EXPIRE", "EXPIRE"), ("expire k", "expire"), ("EXPIRE k 1 2", "EXPIRE"), ("TTL", "TTL"),
            ("Ttl a b", "Ttl"), ("CONFIG", "CONFIG"), ("Config Set", "Config Set"),
            ("CONFIG SET maxmemory", "CONFIG SET"), ("CONFIG SET maxmemory 1 2", "CONFIG SET"),
            ("CONFIG GET", "CONFIG GET"), ("INFO", "INFO"), ("info memory x", "info memory"),
        ]:
            self.assertEqual(self.do(line), f"(error) ERR wrong number of arguments for '{name}' command")
        for line, name in [
            ("CONFIG RESET", "CONFIG RESET"), ("Info cpu", "Info cpu"), ("CONFIG SET timeout 3", "CONFIG SET timeout"),
            ("CONFIG GET timeout", "CONFIG GET timeout"), ("PEXPIRE k 1", "PEXPIRE"),
        ]:
            self.assertEqual(self.do(line), f"(error) ERR unknown command '{name}'")

    def test_messages_are_exact(self) -> None:
        self.assertEqual(main.INTEGER_ERROR, INTEGER_ERROR)
        self.assertEqual(main.OOM_ERROR, OOM_ERROR)


def has(names: list[str], name: str) -> bool:
    for item in names:
        if item == name:
            return True
    return False


def count_later_than(seconds: int) -> int:
    """test_many_expire_at_once에서 seconds초 뒤에 남아 있어야 할 키의 수입니다."""
    total = 0
    for i in range(500):
        if i % 7 + 1 > seconds:
            total += 1
    return total


if __name__ == "__main__":
    unittest.main()
