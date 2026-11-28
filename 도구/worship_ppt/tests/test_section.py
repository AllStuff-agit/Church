import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from PIL import Image
from pptx import Presentation
from pptx.util import Emu, Pt

from section import (BOX, CM_PT, INSET_H_CM, TITLE_EM_PT, fit, ink_span, layout, make_section, max_line_width,
                     text_width, title_glyphs, wrap)
from theme import find_shape

LONG_ANSWER = ("하나님의 도우심을 받아서, 우리는 복음을 전파하며 그리스도의 모범을 따라 살겠습니다. "
               "우리는 사랑과 용서의 공동체가 되어서, 이들이 하나님을 믿는 믿음 안에서 자라도록 도와주겠습니다. "
               "우리는 이 어린이(사람)들이 주님의 참 제자가 되며, 생명으로 인도하는 길을 걷도록 위하여 기도하겠습니다.")
LONG_QUESTION = "여러분은 지금 여러분 앞에 있는 이 어린이들을 받아들이고, 그리스도인의 신앙과 삶 안에서 서로 양육하며, 물심양면으로 돌보아 주겠습니까?"


class SectionTest(unittest.TestCase):
    def test_make_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            Image.new("RGB", (300, 200), "steelblue").save(d / "bg.jpg")  # 16:9가 아닌 사진도 잘라서 씀
            spec = {"배경": str(d / "bg.jpg"),
                    "장": [{"제목": "예식사"},
                          {"구분": "신앙의 고백", "묶음": [["집례자", "첫 줄\n당신은 하나님을 믿습니까?"],
                                                     ["부모와 후견인과 회중", "나는 하나님을 믿습니다."]]}]}
            (d / "섹션-시험.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            prs = Presentation(str(make_section(d / "섹션-시험.json")))
            self.assertEqual((prs.slide_width, prs.slide_height), (12192000, 6858000))
            self.assertEqual(len(prs.slides), 2)
            for s in prs.slides:
                self.assertIsNotNone(s._element.cSld.find(
                    "{http://schemas.openxmlformats.org/presentationml/2006/main}bg"))
            letters = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.name.startswith("제목글자")]
            self.assertEqual("".join(letters), "예식사")  # 글자마다 상자 하나(성찬식 표지처럼 배치)
            self.assertEqual(find_shape(prs.slides[1], "구분").text_frame.text, "신앙의 고백")
            paras = [p.text for p in find_shape(prs.slides[1], "본문").text_frame.paragraphs]
            self.assertEqual(paras, ["집례자", "첫 줄", "당신은 하나님을 믿습니까?",
                                     "부모와 후견인과 회중", "나는 하나님을 믿습니다."])
            self.assertTrue(find_shape(prs.slides[1], "본문").text_frame.paragraphs[4].runs[0].font.bold)

    def test_title_rhythm_and_center(self):
        # 글자마다 크기·높이를 조금씩만 달리한다(계단식으로 크게 내려가지 않게), 끝 조사 '와'는 작게·아래로
        glyphs = title_glyphs("세례증서 수여")
        self.assertTrue(all(0.9 <= g[1] <= 1.0 and 0 <= g[2] <= 0.15 for g in glyphs), glyphs)
        wa = title_glyphs("세례와 안수")[2]
        self.assertEqual(wa[0], "와")
        self.assertLess(wa[1], 0.9)
        self.assertGreater(wa[2], 0.15)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            Image.new("RGB", (300, 200), "steelblue").save(d / "bg.jpg")
            spec = {"배경": str(d / "bg.jpg"), "장": [{"제목": "기도"}]}
            (d / "섹션-시험.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            prs = Presentation(str(make_section(d / "섹션-시험.json")))
            letters = [sh for sh in prs.slides[0].shapes if sh.name.startswith("제목글자")]
            g, em = title_glyphs("기도"), Pt(TITLE_EM_PT)
            ink_l = letters[0].left + g[0][1] * ink_span(g[0][0])[0] * em
            ink_r = letters[-1].left + g[-1][1] * ink_span(g[-1][0])[1] * em
            # 글자 상자가 아니라 한글 윤곽이 화면 가로 정가운데
            self.assertAlmostEqual((ink_l + ink_r) / 2, prs.slide_width / 2, delta=Pt(1))

    def test_make_section_with_file_and_hymn(self):
        # 성찬식처럼 사용자가 디자인한 장 → 찬송 일부 절 → 같은 장
        def deck(path: Path, n: int, width: int) -> Path:
            prs = Presentation()
            prs.slide_width, prs.slide_height = Emu(width), Emu(round(width * 9 / 16))
            for i in range(n):
                s = prs.slides.add_slide(prs.slide_layouts[6])
                s.shapes.add_textbox(0, 0, Emu(1000000), Emu(500000)).text_frame.text = f"{path.stem} {i + 1}"
            prs.save(path)
            return path

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            hymns = d / "hymns"
            hymns.mkdir()
            deck(hymns / "새찬송가_273장.pptx", 3, 9144000)  # 곡 파일은 대개 25.4cm 폭
            orig = deck(d / "원본.pptx", 1, 12192000)
            spec = {"장": [{"파일": str(orig), "장": [1]}, {"찬송": 273, "장": [1, 3]}, {"파일": str(orig), "장": [1]}]}
            (d / "섹션-성찬식.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            prs = Presentation(str(make_section(d / "섹션-성찬식.json", hymn_dir=hymns)))
            self.assertEqual((prs.slide_width, prs.slide_height), (12192000, 6858000))
            self.assertEqual([s.shapes[0].text_frame.text for s in prs.slides],
                             ["원본 1", "새찬송가_273장 1", "새찬송가_273장 3", "원본 1"])

    def test_wrap_keeps_words_and_avoids_orphan(self):
        max_w = max_line_width()
        lines = wrap(LONG_ANSWER, 26, True, max_w)
        self.assertEqual(" ".join(lines).split(), LONG_ANSWER.split())  # 낱말을 자르거나 빠뜨리지 않음
        self.assertTrue(all(text_width(l, 26, True) <= max_w for l in lines))
        self.assertGreater(len(lines[-1].split()), 1)  # 마지막 줄에 낱말 하나만 남지 않음
        self.assertEqual(wrap("짧은 줄", 36, False, max_w), ["짧은 줄"])
        opening = ("(전체 회중을 향하여) 형제 자매들이여, 주 예수 그리스도께서 우리를 부르시고 세례를 주심으로 "
                   "우리를 거룩한 교회의 일원이 되게 하셨습니다.")
        self.assertFalse(any(l.endswith(("주", "예수")) for l in wrap(opening, 34, False, max_w)))  # 이름은 나누지 않음

    def test_fit_picks_largest_size_that_fits(self):
        room = (BOX[3] / 360000 - INSET_H_CM) * CM_PT
        self.assertEqual(fit([("집례자", "당신은 성령을 믿습니까?"), ("회중", "아멘.")]), (36, 1.2))
        size, spacing = fit([("집례자", LONG_QUESTION), ("회중", LONG_ANSWER)])  # 세례식에서 가장 긴 장
        self.assertEqual(size, 26)
        self.assertLessEqual(layout([("집례자", LONG_QUESTION), ("회중", LONG_ANSWER)], size, spacing)[1], room)


if __name__ == "__main__":
    unittest.main()
