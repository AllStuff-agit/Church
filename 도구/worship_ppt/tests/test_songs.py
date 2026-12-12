import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import songs as MODULE

BASE = "https://cwy0675.tistory.com"


class TistorySearchTests(unittest.TestCase):
    def test_builds_internal_tistory_search_url(self):
        url = MODULE.build_site_search_url("찬송을 부르세요", BASE)

        self.assertEqual(
            url,
            "https://cwy0675.tistory.com/search/%EC%B0%AC%EC%86%A1%EC%9D%84%20%EB%B6%80%EB%A5%B4%EC%84%B8%EC%9A%94",
        )
        self.assertNotIn("google.com", url)
        self.assertNotIn("keyword=", url)

    def test_prefers_direct_song_post_over_child_song_result(self):
        html = """
        <a href="/entry/어린이-찬송가-412장-찬송을-부르세요-찬송을-부르세요-NWC-PPT-악보-가사">
          어린이 찬송가 412장 찬송을 부르세요 찬송을 부르세요 NWC PPT 악보 가사
        </a>
        <a href="/entry/찬송을-부르세요-NWC-PPT악보">
          찬송을 부르세요 찬송을 부르세요 놀라운 일이 생깁니다 NWC PPT 악보 가사
        </a>
        """

        candidates = MODULE.extract_site_search_candidates(html, BASE)
        chosen = MODULE.choose_site_search_result("찬송을 부르세요", candidates)

        self.assertEqual(chosen, f"{BASE}/entry/찬송을-부르세요-NWC-PPT악보")

    def test_selects_only_wide(self):
        attachments = [
            {"url": "https://cdn.example/song.nwc", "label": "song.nwc"},
            {"url": "https://cdn.example/song.PPT", "label": "song.PPT"},
            {"url": "https://cdn.example/song_Wide.PPT", "label": "song_Wide.PPT"},
        ]

        self.assertEqual(MODULE.select_ppt_attachment(attachments), "https://cdn.example/song_Wide.PPT")

    def test_no_wide_returns_none(self):
        # 16:9만 쓴다: 4:3(_Wide 아님) 첨부만 있으면 받지 않는다
        attachments = [
            {"url": "https://cdn.example/song.nwc", "label": "song.nwc"},
            {"url": "https://cdn.example/song.PPT", "label": "song.PPT"},
        ]

        self.assertIsNone(MODULE.select_ppt_attachment(attachments))

    def test_collect_attachments_by_label(self):
        # 실제 티스토리 첨부: 주소에 확장자가 없고 글자에만 파일 이름이 있다
        html = """
        <a href="https://t1.daumcdn.net/cfile/tistory/997602475E2BFEAB33">곡.nwc</a>
        <a href="https://t1.daumcdn.net/cfile/tistory/99BA55395E2BFEAB36">곡.PPT</a>
        <a href="https://t1.daumcdn.net/cfile/tistory/99F81F3E5E2BFEAB32">곡_Wide.PPT</a>
        <a href="/category">카테고리</a>
        """
        links = MODULE.collect_attachments(html, f"{BASE}/entry/곡")
        self.assertEqual(MODULE.select_ppt_attachment(links),
                         "https://t1.daumcdn.net/cfile/tistory/99F81F3E5E2BFEAB32")

    def test_search_file(self):
        found = MODULE.search_file(MODULE.SONG_DIR, "주 품에 품으소서")
        self.assertEqual(found[0]["file"].name, "주 품에 품으소서.PPT")
        self.assertEqual(MODULE.search_file(MODULE.SONG_DIR, "없는곡제목123"), [])

    def test_does_not_treat_comment_password_field_as_protected_post(self):
        html = """
        <div class="entry"><a href="https://cdn.example/song.PPT">song.PPT</a></div>
        <form action="/comment/add/5527">
          <input type="password" name="password" id="password_5527" />
          <textarea name="comment"></textarea>
        </form>
        """

        self.assertFalse(MODULE.is_password_protected_post(html))

    def test_detects_tistory_protected_post_marker(self):
        html = """
        <div class="entryProtected">
          보호되어 있는 글입니다. 내용을 보시려면 비밀번호를 입력하세요.
          <form action="/entry/password" method="post">
            <input type="password" name="password" />
          </form>
        </div>
        """

        self.assertTrue(MODULE.is_password_protected_post(html))

    def test_find_post_tries_lyrics_first(self):
        # '꽃들도'(제목)는 첫 페이지 30개에 다른 곡만 나오고, 첫 가사로는 그 글 하나만 나왔다
        pages = {
            MODULE.build_site_search_url("이곳에 생명샘", BASE):
                '<a href="/entry/이곳에-생명샘-솟아나-꽃들도-NWC-PPT-악보-가사">이곳에 생명샘 솟아나 꽃들도</a>',
            MODULE.build_site_search_url("꽃들도", BASE):
                '<a href="/entry/길가에-피어-있는-꽃들도-NWC-PPT-악보-가사">길가에 피어 있는 꽃들도</a>',
        }

        class Sess:
            def get(self, url, timeout):
                return type("R", (), {"text": pages.get(url, ""), "raise_for_status": lambda s: None})()

        url = MODULE.find_post(Sess(), ["이곳에 생명샘", "꽃들도"], BASE)
        self.assertEqual(url, f"{BASE}/entry/이곳에-생명샘-솟아나-꽃들도-NWC-PPT-악보-가사")
        self.assertIsNone(MODULE.find_post(Sess(), ["없는가사"], BASE))


class CheckPptFileTests(unittest.TestCase):
    def _pptx(self, path, width_in):
        from pptx import Presentation
        from pptx.util import Inches
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(width_in), Inches(7.5)
        prs.save(str(path))
        return path

    def test_accepts_16_9_pptx(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(MODULE.check_ppt_file(self._pptx(Path(d) / "a", 13.333)), ".pptx")

    def test_rejects_4_3_and_non_ppt(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "16:9"):
                MODULE.check_ppt_file(self._pptx(Path(d) / "a", 10))
            html = Path(d) / "b"
            html.write_bytes(b"<html>login</html>")
            with self.assertRaisesRegex(ValueError, "PPT"):
                MODULE.check_ppt_file(html)


if __name__ == "__main__":
    unittest.main()
