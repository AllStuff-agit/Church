"""예배 PPT 조립: 구조 템플릿 × 테마 템플릿 × 그 주 내용(json).

사용법 (저장소 루트에서):
  python -X utf8 도구/worship_ppt/assemble.py build --구조 2_템플릿/구조/구조-주일기본.txt \
      --테마 2_템플릿/테마/테마-초록잎들꽃.pptx --내용 내용.json [--출력 경로]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from pptx import Presentation

import slides
from fill import fill_gyodokmun, fill_verses
from sources import REPO, SourceError, display_reference, load_gyodokmun, load_verses, parse_reference
from structure import INSERT_KINDS, THEME_KINDS, parse_structure
from theme import kind_slides, validate_theme
from title import fill_cover

HYMN_DIR = REPO / "1_자료" / "찬송가"
SECTION_DIR = REPO / "2_템플릿" / "섹션"


def section_path(name: str, section_dir: Path) -> Path:
    return Path(section_dir) / f"섹션-{name}.pptx"


def hymn_path(n: int, hymn_dir: Path) -> Path | None:
    for ext in (".ppt", ".pptx", ".PPT", ".PPTX"):
        f = Path(hymn_dir) / f"새찬송가_{int(n):03d}장{ext}"
        if f.exists():
            return f
    return None


def _hymn_numbers(items, content) -> list:
    """구조 순서대로 찬송 항목: 번호가 적힌 항목은 그 번호, 아니면 content['찬송']에서 차례로(번호 또는 찬양곡 경로)."""
    free = iter(content.get("찬송", []))
    return [int(it.arg) if it.arg else next(free, None) for it in items if it.kind == "찬송"]


def hymn_source(entry, hymn_dir: Path) -> Path | None:
    """찬송 항목 → 파일. 숫자면 새찬송가 번호, 아니면 찬양곡 파일 경로(저장소 기준 또는 절대 경로)."""
    if str(entry).isdigit():
        return hymn_path(int(entry), hymn_dir)
    f = REPO / str(entry) if (REPO / str(entry)).exists() else Path(str(entry))
    return f if f.exists() else None


def check_inputs(items, theme_path, content: dict, hymn_dir: Path = HYMN_DIR, section_dir: Path = SECTION_DIR) -> list:
    problems = validate_theme(Path(theme_path), [it.kind for it in items])
    kinds = Counter(it.kind for it in items)
    if kinds["교독문"]:
        try:
            load_gyodokmun(int(content["교독문"]))
        except KeyError:
            problems.append("내용에 '교독문' 번호가 없습니다")
        except ValueError:
            problems.append(f"내용 '교독문'은 숫자만 적어야 합니다: '{content['교독문']}'")
        except SourceError as e:
            problems.append(f"교독문: {e}")
    if kinds["말씀구절"] or kinds["본문표지"]:
        try:
            for p in parse_reference(content["본문"]):
                load_verses(p)
        except KeyError:
            problems.append("내용에 '본문'이 없습니다")
        except SourceError as e:
            problems.append(f"본문: {e}")
    if kinds["본문표지"] and not str(content.get("설교제목", "")).strip():
        problems.append("내용에 '설교제목'이 없습니다")
    for it in items:
        if it.kind == "찬송" and it.arg and not it.arg.isdigit():
            problems.append(f"구조의 '찬송 {it.arg}': 번호는 숫자만 적어야 합니다(예: 찬송 635)")
    if any(problems[-1:]) and "번호는 숫자만" in problems[-1]:
        return problems
    free = sum(1 for it in items if it.kind == "찬송" and not it.arg)
    if len(content.get("찬송", [])) != free:
        problems.append(f"구조에 번호 없는 찬송이 {free}곡인데 내용 '찬송'은 {len(content.get('찬송', []))}곡입니다")
    for n in _hymn_numbers(items, content):
        if n is None or hymn_source(n, hymn_dir) is not None:
            continue
        if str(n).isdigit():
            problems.append(f"찬송 {n}장 파일이 없습니다: {Path(hymn_dir) / f'새찬송가_{int(n):03d}장.ppt'}")
        else:
            problems.append(f"찬송 파일이 없습니다: {n} (찬송가는 번호, 찬양곡은 파일 경로를 적습니다)")
    for it in (it for it in items if it.kind == "섹션"):
        parts = (it.arg or "").split()
        if len(parts) != 1:  # 예식에서 부르는 찬송(세례식 258장 등)은 섹션 템플릿 안에 들어 있다
            problems.append(f"구조의 '섹션 {it.arg or ''}'에는 섹션 이름 하나만 적습니다(예: 섹션 세례식). "
                            "예식 찬송은 섹션 템플릿 안에 넣습니다")
        elif not section_path(parts[0], section_dir).exists():
            problems.append(f"섹션 템플릿이 없습니다: {section_path(parts[0], section_dir)}")
    if kinds["준비찬양"] and not content.get("준비찬양"):
        problems.append("내용에 '준비찬양'이 없습니다")
    if kinds["준비찬양"]:
        with tempfile.TemporaryDirectory() as tmp:
            for path, chorus, pages in song_entries(content):
                if not path.exists():
                    problems.append(f"준비찬양 파일이 없습니다: {path}")
                elif chorus or pages:
                    import insert
                    n = len(Presentation(insert.convert_to_pptx(str(path), tmp)).slides)
                    for label, nums in (("후렴 장", chorus), ("장", pages)):
                        for k in nums or []:
                            if not 1 <= k <= n:
                                problems.append(f"{path.name}: {label} 번호 {k}이(가) 범위(1~{n}) 밖입니다")
    return problems


def song_entries(content: dict) -> list:
    """준비찬양 항목 → [(파일 경로, 후렴 장 번호 또는 None, 쓸 장 번호 또는 None)].
    항목은 경로 문자열 또는 {"파일":…, "후렴":[…], "장":[…]}. 번호는 모두 원본 파일 기준(1부터)."""
    out = []
    for e in content.get("준비찬양", []):
        f, chorus, pages = (e["파일"], e.get("후렴"), e.get("장")) if isinstance(e, dict) else (e, None, None)
        out.append((REPO / f if (REPO / f).exists() else Path(f), chorus, pages))
    return out


def extract_slides(src: Path, numbers: list, out: Path) -> Path:
    """src(pptx)에서 numbers(1부터) 장만 그 순서로 남긴 사본을 out에 만든다."""
    prs = Presentation(str(src))
    lst = prs.slides._sldIdLst
    elems = list(lst)
    keep = [n - 1 for n in numbers]
    for el in elems:
        lst.remove(el)
    for i in keep + [i for i in range(len(elems)) if i not in keep]:
        lst.append(elems[i])
    slides.delete_slides(prs, list(range(len(keep), len(elems))))
    prs.save(str(out))
    return out


def _sections(items, content) -> list:
    """구조 항목 → [(항목, 섹션 이름, 준비찬양 곡 또는 None)]. 준비찬양은 곡마다 '준비찬양 N' 섹션 하나."""
    total = Counter(it.kind for it in items)
    seen = Counter()
    out = []
    for it in items:
        if it.kind == "준비찬양":
            for k, song in enumerate(song_entries(content), 1):
                out.append((it, f"준비찬양 {k}", song))
            continue
        if it.kind == "섹션":
            out.append((it, (it.arg or "").strip(), None))
            continue
        seen[it.kind] += 1
        out.append((it, f"{it.kind} {seen[it.kind]}" if total[it.kind] > 1 else it.kind, None))
    return out


def assemble(structure_path, theme_path, content: dict, out_path, hymn_dir: Path = HYMN_DIR,
             section_dir: Path = SECTION_DIR) -> Path:
    items = parse_structure(Path(structure_path))
    problems = check_inputs(items, theme_path, content, hymn_dir, section_dir)
    if problems:
        raise SystemExit("조립 전 점검 실패:\n- " + "\n- ".join(problems))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation(str(theme_path))
    samples = kind_slides(prs)
    n_samples = len(prs.slides)
    passages = parse_reference(content["본문"]) if "본문" in content else []
    plan = _sections(items, content)

    groups = []
    for it, _, _ in plan:
        if it.kind in INSERT_KINDS:
            groups.append([])
            continue
        copies = [slides.duplicate_slide(prs, i) for i in samples[it.kind]]
        if it.kind == "교독문":
            copies = fill_gyodokmun(prs, copies, load_gyodokmun(int(content["교독문"])))
        elif it.kind == "말씀구절":
            copies = fill_verses(prs, copies[0], passages)
        elif it.kind == "본문표지":
            for c in copies:
                fill_cover(prs, c, display_reference(passages), content["설교제목"])
        groups.append(copies)

    # 구조 순서로 장 재배열 후 견본 원본 삭제
    lst = prs.slides._sldIdLst
    elems = list(lst)
    order = [i for g in groups for i in g] + list(range(n_samples))
    for el in elems:
        lst.remove(el)
    for i in order:
        lst.append(elems[i])
    slides.delete_slides(prs, list(range(len(order) - n_samples, len(order))))
    slides.set_sections(prs, [(name, len(g)) for (_, name, _), g in zip(plan, groups)])
    size = (prs.slide_width, prs.slide_height)
    prs.save(str(out_path))

    # 찬송·준비찬양 끼우기
    import insert as rep
    hymns = iter(_hymn_numbers(items, content))
    with tempfile.TemporaryDirectory() as tmp:
        for k, (it, name, song) in enumerate(plan):
            if it.kind == "찬송":
                srcs = [str(hymn_source(next(hymns), hymn_dir))]
            elif it.kind == "준비찬양":
                path, chorus, pages = song
                full = rep.convert_to_pptx(str(path), tmp)
                srcs = [str(extract_slides(Path(full), pages, Path(tmp) / f"곡_{k}.pptx")) if pages else full]
                if chorus:  # 후렴부터: 후렴 장 → 곡 전체
                    srcs.insert(0, str(extract_slides(Path(full), chorus, Path(tmp) / f"후렴_{k}.pptx")))
            elif it.kind == "섹션":  # 섹션 템플릿 장을 통째로
                srcs = [str(section_path(name, section_dir))]
            else:
                continue
            pptxs = []
            for j, s in enumerate(srcs):
                f = Path(rep.convert_to_pptx(s, tmp))
                if Path(tmp) not in f.parents:  # .pptx 원본은 그대로 돌아오므로 사본을 고친다
                    f = Path(shutil.copy(f, Path(tmp) / f"사본_{k}_{j}.pptx"))
                rep.fit_slide_size(str(f), *size)  # 곡 파일은 대개 25.4cm 폭이라 테마 크기로 키운다
                pptxs.append(str(f))
            rep.replace_section_zip(str(out_path), name, pptxs, tmp)
    return out_path


def main(argv=None):
    if os.name == "nt" and os.environ.get("TEMP"):
        # TMPDIR가 이스트소프트 폴더(…\ESTsoft\CreatorTemp)를 가리키면 그곳에 만든 변환 파일이 잠겨 조립이 멈춘다
        tempfile.tempdir = os.environ["TEMP"]
    ap = argparse.ArgumentParser(description="예배 PPT 조립")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--구조", required=True)
    b.add_argument("--테마", required=True)
    b.add_argument("--내용", required=True)
    b.add_argument("--출력")
    r = sub.add_parser("render")
    r.add_argument("파일")
    r.add_argument("--폴더", help="PNG 저장 폴더(기본: 임시 폴더)")
    v = sub.add_parser("verify")
    v.add_argument("파일")
    v.add_argument("--내용", required=True)
    s = sub.add_parser("search", help="1_자료/찬양곡에서 곡 찾기(없으면 종료 코드 2)")
    s.add_argument("제목")
    d = sub.add_parser("download", help="티스토리에서 16:9(_Wide) 곡 내려받기(없으면 종료 코드 2)")
    d.add_argument("제목")
    d.add_argument("--가사", help="악보 첫 가사(먼저 이것으로 검색한다)")
    fe = sub.add_parser("fetch", help="사용자가 고른 주소의 16:9 PPT를 검사해 찬양곡 폴더에 저장(문제 있으면 종료 코드 2)")
    fe.add_argument("주소")
    fe.add_argument("--제목", required=True, help="저장할 파일 이름(곡 제목)")
    fe.add_argument("--참조", help="Referer로 보낼 글 주소(기본: 파일 주소의 사이트)")
    fe.add_argument("--폴더", help="저장 폴더(기본: 1_자료/찬양곡). 고르기 전 후보는 작업 폴더에 받는다")
    t = sub.add_parser("check-theme", help="테마 템플릿 점검(문제 있으면 종료 코드 1)")
    t.add_argument("테마")
    t.add_argument("--구조", help="이 구조에 쓰이는 종류만 점검(기본: 9종 모두)")
    ms = sub.add_parser("make-section", help="섹션 문구 json으로 섹션 템플릿 pptx 만들기(기본: json 옆 같은 이름 .pptx)")
    ms.add_argument("json")
    ms.add_argument("--출력", help="만들 pptx 경로(예: 2_템플릿/섹션/섹션-세례식.pptx)")
    f = sub.add_parser("fix-background", help="흰 바탕 악보 섹션에 다른 섹션 배경 넣기")
    f.add_argument("파일")
    f.add_argument("--섹션", required=True, action="append")
    f.add_argument("--배경", required=True)
    args = ap.parse_args(argv)
    import check
    import songs

    if args.cmd == "search":
        found = songs.search_file(songs.SONG_DIR, args.제목)
        if not found:
            print(f"NOT_FOUND: '{args.제목}' (폴더: {songs.SONG_DIR})")
            sys.exit(2)
        for i, r in enumerate(found, 1):
            print(f"  {'★' if r['score'] == 2 else '○'} [{i}] {r['file'].name}")
        print(f"BEST_MATCH: {found[0]['file']}")
        return
    if args.cmd == "download":
        got = songs.tistory_download(args.제목, str(songs.SONG_DIR), lyrics=args.가사)
        if not got:
            print(f"NOT_FOUND: 티스토리에 '{args.제목}' 16:9(_Wide) 파일이 없습니다. 구글 검색으로 후보를 찾아 사용자에게 고르게 하세요.")
            sys.exit(2)
        print(f"DOWNLOADED: {got}\nBEST_MATCH: {got}")
        return
    if args.cmd == "fetch":
        try:
            folder = Path(args.폴더) if args.폴더 else songs.SONG_DIR
            folder.mkdir(parents=True, exist_ok=True)
            got = songs.fetch_url(args.주소, args.제목, folder, referer=args.참조)
        except ValueError as e:
            print(f"FETCH_FAILED: {e}")
            sys.exit(2)
        print(f"DOWNLOADED: {got}\nBEST_MATCH: {got}")
        return
    if args.cmd == "check-theme":
        kinds = [it.kind for it in parse_structure(Path(args.구조))] if args.구조 else list(THEME_KINDS)
        prs = Presentation(args.테마)
        for name, idx in slides.sections(prs):
            print(f"  {name}: {len(idx)}장")
        problems = validate_theme(Path(args.테마), kinds)
        print("테마 점검: 문제 없음" if not problems else "테마 점검: 고칠 곳 있음\n- " + "\n- ".join(problems))
        sys.exit(1 if problems else 0)
    if args.cmd == "make-section":
        from section import make_section
        out = make_section(Path(args.json), args.출력)
        print(f"섹션 템플릿: {out} ({len(Presentation(str(out)).slides)}장)")
        return
    if args.cmd == "fix-background":
        from background import fix_section_background
        for sec in args.섹션:
            print(f"  [{sec}] 배경 보완 {fix_section_background(args.파일, sec, args.배경)}장 (배경: {args.배경})")
        return
    render, verify = check.render, check.verify

    if args.cmd == "render":
        out_dir = Path(args.폴더) if args.폴더 else Path(tempfile.mkdtemp(prefix="worship_render_"))
        print(f"모아보기: {render(Path(args.파일), out_dir)}")
        return
    content = json.loads(Path(args.내용).read_text(encoding="utf-8"))
    if args.cmd == "verify":
        problems = verify(Path(args.파일), content)
        print("대조 결과: 원본과 일치" if not problems else "대조 결과: 다른 곳 있음\n- " + "\n- ".join(problems))
        sys.exit(1 if problems else 0)
    out = Path(args.출력) if args.출력 else REPO / "4_예배PPT/주일" / f"{content['date']}_주일.pptx"
    out = assemble(Path(args.구조), Path(args.테마), content, out)
    prs = Presentation(str(out))
    print(f"완료: {out.relative_to(REPO) if out.is_relative_to(REPO) else out}")
    for name, idx in slides.sections(prs):
        print(f"  {name}: {len(idx)}장")
    problems = verify(out, content)
    print("대조 결과: 원본과 일치" if not problems else "대조 결과: 다른 곳 있음\n- " + "\n- ".join(problems))
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
