import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

import assemble


class CliTest(unittest.TestCase):
    def test_search_found(self):
        out = io.StringIO()
        with redirect_stdout(out):
            assemble.main(["search", "주 품에 품으소서"])
        self.assertIn("BEST_MATCH:", out.getvalue())

    @unittest.skipUnless(os.name == "nt", "Windows 전용")
    def test_uses_windows_temp_not_tmpdir(self):
        # 이 PC는 TMPDIR가 이스트소프트 폴더를 가리키고, 그곳에 만든 변환 파일이 잠겨 조립이 멈췄다
        with tempfile.TemporaryDirectory() as d:
            tmpdir, temp = Path(d) / "a", Path(d) / "b"
            tmpdir.mkdir()
            temp.mkdir()
            with patch.dict(os.environ, {"TMPDIR": str(tmpdir), "TEMP": str(temp)}), \
                    patch("tempfile.tempdir", None), redirect_stdout(io.StringIO()):
                assemble.main(["search", "주 품에 품으소서"])
                self.assertEqual(tempfile.gettempdir(), str(temp))

    def test_search_missing_exits_2(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
            assemble.main(["search", "없는곡제목123"])
        self.assertEqual(cm.exception.code, 2)

    def test_download_missing_exits_2(self):
        with patch("songs.tistory_download", return_value=None), redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as cm:
            assemble.main(["download", "없는곡"])
        self.assertEqual(cm.exception.code, 2)

    def test_download_passes_lyrics(self):
        with patch("songs.tistory_download", return_value=None) as dl, redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit):
            assemble.main(["download", "꽃들도", "--가사", "이곳에 생명샘"])
        self.assertEqual(dl.call_args.kwargs["lyrics"], "이곳에 생명샘")

    def test_fetch_rejects_bad_file_exits_2(self):
        with patch("songs.fetch_url", side_effect=ValueError("PPT 파일이 아닙니다")), \
                redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as cm:
            assemble.main(["fetch", "https://example.com/x", "--제목", "곡"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("PPT 파일이 아닙니다", out.getvalue())

    def test_fetch_candidate_folder(self):  # 고르기 전 후보는 찬양곡 폴더가 아니라 작업 폴더에 받는다
        with tempfile.TemporaryDirectory() as d, patch("songs.fetch_url", return_value="x") as fu, \
                redirect_stdout(io.StringIO()):
            assemble.main(["fetch", "https://example.com/x", "--제목", "곡", "--폴더", str(Path(d) / "후보")])
            self.assertEqual(fu.call_args.args[2], Path(d) / "후보")
            self.assertTrue((Path(d) / "후보").is_dir())

    def test_build_exits_1_on_verify_problems(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.json"
            f.write_text(json.dumps({"date": "261101"}), encoding="utf-8")
            with patch("assemble.assemble", return_value=Path(d) / "x.pptx"), \
                    patch("assemble.Presentation"), patch("slides.sections", return_value=[]), \
                    patch("check.verify", return_value=["다름"]), redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as cm:
                assemble.main(["build", "--구조", "s", "--테마", "t", "--내용", str(f), "--출력", str(Path(d) / "x.pptx")])
            self.assertEqual(cm.exception.code, 1)


    def test_check_theme(self):
        from fixtures import make_mini_theme
        with tempfile.TemporaryDirectory() as d:
            ok = make_mini_theme(Path(d) / "ok.pptx")
            out = io.StringIO()
            with redirect_stdout(out), self.assertRaises(SystemExit) as cm:
                assemble.main(["check-theme", str(ok)])
            self.assertEqual(cm.exception.code, 0)
            self.assertIn("문제 없음", out.getvalue())
            bad = make_mini_theme(Path(d) / "bad.pptx", skip_kind="소식")
            out = io.StringIO()
            with redirect_stdout(out), self.assertRaises(SystemExit) as cm:
                assemble.main(["check-theme", str(bad)])
            self.assertEqual(cm.exception.code, 1)
            self.assertIn("소식 슬라이드가 없습니다", out.getvalue())
            # 구조에 없는 종류는 따지지 않는다
            s = Path(d) / "s.txt"
            s.write_text("대기\n찬송\n엔딩\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
                assemble.main(["check-theme", str(bad), "--구조", str(s)])
            self.assertEqual(cm.exception.code, 0)

if __name__ == "__main__":
    unittest.main()
