import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from store import Store
from main import execute, run, tokenize


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store()

    def do(self, line: str) -> str:
        return execute(self.store, tokenize(line))

    def test_all_commands(self) -> None:
        self.assertEqual(self.do("keys"), "(empty array)")
        self.assertEqual(self.do("GET a"), "(nil)")
        self.assertEqual(self.do('set a "hello world"'), "OK")
        self.assertEqual(self.do("GeT a"), '"hello world"')
        self.assertEqual(self.do("SET a 2"), "OK")
        self.assertEqual(self.do("dbsize"), "(integer) 1")
        self.assertEqual(self.do("EXISTS a"), "(integer) 1")
        self.assertEqual(self.do("KEYS"), '1. "a"')
        self.assertEqual(self.do("DEL a"), "(integer) 1")
        self.assertEqual(self.do("DEL a"), "(integer) 0")
        self.assertEqual(self.do("EXISTS a"), "(integer) 0")

    def test_errors(self) -> None:
        self.assertEqual(self.do("Ping x"), "(error) ERR unknown command 'Ping'")
        for line in ["Set a", "SET a b c", "GET", "del a b", "exists", "DBSIZE x", "KEYS *", "exit now"]:
            name = line.split()[0]
            self.assertEqual(
                self.do(line), f"(error) ERR wrong number of arguments for '{name}' command"
            )

    def test_tokenize(self) -> None:
        self.assertEqual(tokenize('  SET  k "a  b"  '), ["SET", "k", "a  b"])
        self.assertEqual(tokenize('SET k ""'), ["SET", "k", ""])
        self.assertEqual(tokenize('SET k "abc'), ["SET", "k", '"abc'])
        self.assertEqual(tokenize('SET k a"b'), ["SET", "k", 'a"b'])
        self.assertEqual(tokenize('SET k "a"b'), ["SET", "k", '"a"b'])
        self.assertEqual(tokenize('"'), ['"'])
        self.assertEqual(tokenize("   "), [])


class ReplTest(unittest.TestCase):
    def session(self, *lines: object) -> str:
        out = io.StringIO()
        with patch("builtins.input", side_effect=list(lines)), redirect_stdout(out):
            run()
        return out.getvalue()

    def test_quit_and_blank(self) -> None:
        self.assertEqual(self.session("", "SET a 1", "QUIT"), "OK\n")
        self.assertEqual(self.session("Exit"), "")

    def test_eof_and_interrupt(self) -> None:
        self.assertEqual(self.session(EOFError()), "\n")
        self.assertEqual(self.session(KeyboardInterrupt()), "\n")


if __name__ == "__main__":
    unittest.main()
