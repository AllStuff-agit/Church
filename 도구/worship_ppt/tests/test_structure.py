import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from sources import REPO
from structure import Item, THEME_KINDS, parse_structure


class StructureTest(unittest.TestCase):
    def test_default_structure(self):
        items = parse_structure(REPO / "2_템플릿/구조/구조-주일기본.txt")
        self.assertEqual(len(items), 15)
        self.assertEqual(items[0], Item("대기", None))
        self.assertEqual(items[12], Item("찬송", "635"))
        self.assertEqual(len(THEME_KINDS), 9)

    def test_blank_and_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.txt"
            f.write_text("  대기  \n\n찬송   635\n", encoding="utf-8")
            self.assertEqual(parse_structure(f), [Item("대기", None), Item("찬송", "635")])

    def test_other_names(self):
        # 9종 밖의 이름(입당예배의 축사 등)도 읽는다. 테마에 그 섹션이 있는지는 조립 전 점검이 본다
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.txt"
            f.write_text("대기\n축사\n", encoding="utf-8")
            self.assertEqual(parse_structure(f), [Item("대기", None), Item("축사", None)])


if __name__ == "__main__":
    unittest.main()
