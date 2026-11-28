"""섹션 템플릿(세례식·성찬식 등) 만들기: json 문구 + 배경 사진 → 2_템플릿/섹션/섹션-이름.pptx.
json과 재료(배경 사진, 디자인한 장 사본)는 임시 폴더에 두고, 완성본만 `make-section … --출력`으로 2_템플릿/섹션에 저장한다.

json: {"배경": "로컬전용/작업/템플릿/배경-세례식.jpg",
       "장": [{"제목": "예식사"},
              {"구분": "예식사", "묶음": [["집례자", "…"], ["회중", "네."]]},
              {"파일": "로컬전용/작업/템플릿/원본-성찬식.pptx", "장": [1]},
              {"찬송": 273, "장": [1, 2, 7, 8]}]}
- 제목 장: 바탕 큰 한글 제목만 가로 정가운데에. 내용 장: 왼쪽 위 구분 + 거의 불투명한 흰 판 위에 역할 이름과 문구(응답은 굵게).
- 파일·찬송 장: 그 PPT(찬송은 새찬송가 번호)에서 `장` 번호(1부터)의 장만 가져와 16:9로 맞춘다. 적힌 순서대로 합친다.
- 배경은 슬라이드 자체 배경(<p:bg>)으로 넣어 예배 PPT에 끼워도 그대로 남는다.
- 줄내림은 PowerPoint에 맡기지 않는다. 맑은 고딕 글자 폭을 재서 낱말 단위로 나누고(낱말 중간 끊김·외톨이 끝 낱말 방지,
  쉼표·마침표 뒤 우선), 본문 크기는 판에 들어가는 가장 큰 값을 고른다. 문구의 `\n`은 그 자리에서 문단을 나눈다.
"""
import json
import tempfile
from functools import lru_cache
from pathlib import Path

from lxml import etree
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Cm, Emu, Pt

from sources import REPO

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
FONT = "맑은 고딕"
FONT_DIR = Path("C:/Windows/Fonts")
W, H = 12192000, 6858000
LEAD = "집례자"  # 이 역할은 보통 글씨, 나머지(부모와 후견인·회중 등) 응답은 굵게
LEAD_COLOR, ANSWER_COLOR = "333333", "0E3A5B"

LABEL_PT, ROLE_PT = 26, 24
# 제목 장: 한글 제목(바탕)만 윤곽 기준으로 화면 가로 정가운데(영문 부제는 쓰지 않는다). 크기는 pt, 위치는 글자 크기(em) 대비
# 세례식 사진은 물보라가 약 7.25cm부터 드문드문, 8cm부터 빽빽하다 → 한글 상자 위 3.9cm(윤곽 아래 끝 약 7.5cm)
TITLE_FONT, TITLE_EM_PT, TITLE_TOP_CM = "바탕", 84, 3.9
# 글자 순번별 (크기 비율, 내림 em): 조금씩만 달리한다(성찬식 표지처럼 계단식으로 내려가지 않게)
RHYTHM = ((1.0, 0.0), (0.95, 0.07), (1.0, 0.02), (0.94, 0.1))
TITLE_ADVANCE, TITLE_WORD_GAP, TITLE_BOX_H = 0.86, 0.38, 1.29
PARTICLE_SCALE = 0.8
SIZES = (36, 34, 32, 30, 28, 26)  # 본문 후보. 판에 들어가는 가장 큰 값을 쓴다
LINE_SPACING, TIGHT_SPACING, LINE_GAP_PT, BLOCK_GAP_PT = 1.2, 1.1, 4, 20
CM_PT = 72 / 2.54
BOX = (Cm(2.4), Cm(3.0), Cm(29.07), Cm(14.7))  # 판 안 본문 글상자
INSET_W_CM, INSET_H_CM = 0.508, 0.254  # python-pptx 글상자 기본 안쪽 여백(좌우 0.1in씩, 위아래 0.05in씩)
WRAP_SAFE = 0.98  # 줄 폭 여유: PowerPoint가 다시 줄을 바꾸지 않게
KEEP_TOGETHER = (("주", "예수"), ("예수", "그리스도"))  # 이 짝 사이에서는 줄을 바꾸지 않는다('주 예수 그리스도께서')


@lru_cache(None)
def _font(bold: bool):
    path = FONT_DIR / ("malgunbd.ttf" if bold else "malgun.ttf")
    return ImageFont.truetype(str(path), 1000) if path.exists() else None


def text_width(text: str, size: float, bold: bool) -> float:
    """pt 단위 글자 폭. 맑은 고딕 파일이 없으면 한글 1em, 그 밖 0.5em으로 어림한다."""
    f = _font(bold)
    if f is None:
        return size * sum(1.0 if ord(c) >= 0x1100 else 0.5 for c in text)
    return f.getlength(text) * size / 1000


def line_height(size: float, spacing: float = 1.0) -> float:
    """한 줄 높이(pt). 맑은 고딕 ascent+descent(1.33em)로 넉넉히 잡는다(PowerPoint 기준)."""
    f = _font(False)
    asc, desc = f.getmetrics() if f else (1089, 242)
    return size * (asc + desc) / 1000 * spacing


def _tokens(text: str) -> list:
    """띄어쓰기 단위 낱말. KEEP_TOGETHER 짝은 한 덩어리로 묶는다(예: '예수 그리스도께서')."""
    out = []
    for w in text.split():
        if out and any(out[-1].split()[-1] == a and w.startswith(b) for a, b in KEEP_TOGETHER):
            out[-1] += " " + w
        else:
            out.append(w)
    return out


def wrap(text: str, size: float, bold: bool, max_w: float) -> list:
    """낱말 단위 줄나눔. 줄 수는 가장 적게, 그 안에서 줄 길이를 고르게 하고 쉼표·마침표·물음표 뒤 끊기를 우선한다.
    마지막 줄이 낱말 하나뿐이거나 아주 짧으면 벌점을 준다. 한 낱말이 줄보다 길면 그 낱말만 한 줄에 둔다."""
    words = _tokens(text)
    if not words:
        return [""]
    widths = [text_width(w, size, bold) for w in words]
    space = text_width(" ", size, bold)

    def span(i, j):
        return sum(widths[i:j]) + space * (j - i - 1)

    lines_min, cur = 1, widths[0]  # 앞에서부터 채우면 줄 수가 가장 적다
    for w in widths[1:]:
        if cur + space + w > max_w:
            lines_min, cur = lines_min + 1, w
        else:
            cur += space + w
    n, inf = len(words), float("inf")
    cost = [[inf] * (lines_min + 1) for _ in range(n + 1)]
    back = [[0] * (lines_min + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for m in range(1, lines_min + 1):
        for j in range(1, n + 1):
            for i in range(j - 1, -1, -1):
                w = span(i, j)
                if w > max_w and j - i > 1:
                    break
                if cost[i][m - 1] == inf:
                    continue
                if j == n:  # 마지막 줄은 짧아도 되지만 외톨이 낱말은 피한다
                    c = 40.0 if m > 1 and (j - i == 1 or w < 0.25 * max_w) else 0.0
                else:
                    end = words[j - 1].rstrip("”’\")")[-1:]  # 따옴표·괄호 뒤의 문장부호를 본다
                    c = ((max_w - w) / max_w) ** 2 * 100 - (18.0 if end in ".?!" else 6.0 if end == "," else 0.0)
                    # 줄 끝에 한 글자 낱말('이', '온')이 매달리거나 '것'이 앞말과 떨어지면 어색하다
                    if len(words[j - 1]) == 1 or words[j].startswith("것"):
                        c += 15.0
                if cost[i][m - 1] + c < cost[j][m]:
                    cost[j][m], back[j][m] = cost[i][m - 1] + c, i
    lines, j, m = [], n, lines_min
    while j > 0:
        i = back[j][m]
        lines.append(" ".join(words[i:j]))
        j, m = i, m - 1
    return lines[::-1]


def max_line_width() -> float:
    return (BOX[2] / 360000 - INSET_W_CM) * CM_PT * WRAP_SAFE


def layout(blocks, size: float, spacing: float = LINE_SPACING) -> tuple:
    """[(역할, [문단마다 줄 목록])]과 예상 높이(pt)."""
    out, h = [], 0.0
    for k, (role, text) in enumerate(blocks):
        h += (BLOCK_GAP_PT if k else 0) + line_height(ROLE_PT)
        paras = [wrap(t, size, role != LEAD, max_line_width()) for t in text.split("\n")]
        h += sum(LINE_GAP_PT + len(lines) * line_height(size, spacing) for lines in paras)
        out.append((role, paras))
    return out, h


def fit(blocks) -> tuple:
    """(본문 크기, 줄 간격): 판(본문 글상자)에 들어가는 가장 큰 크기. 가장 작은 크기로도 넘치면 줄 간격을 1.1로 줄인다."""
    room = (BOX[3] / 360000 - INSET_H_CM) * CM_PT
    for s in SIZES:
        if layout(blocks, s)[1] <= room:
            return s, LINE_SPACING
    return SIZES[-1], TIGHT_SPACING


def font_size(blocks) -> int:
    return fit(blocks)[0]


def crop_16_9(src: Path, out: Path) -> Path:
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    w, h = im.size
    if w / h > 16 / 9:
        nw = round(h * 16 / 9)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = round(w * 9 / 16)
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im.resize((2560, 1440), Image.LANCZOS).save(out, quality=90)
    return out


def _set_bg(slide, img: Path):
    _, rid = slide.part.get_or_add_image_part(str(img))
    slide._element.cSld.insert(0, etree.fromstring(
        f'<p:bg xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"><p:bgPr><a:blipFill dpi="0" rotWithShape="1">'
        f'<a:blip r:embed="{rid}"/><a:srcRect/><a:stretch><a:fillRect/></a:stretch></a:blipFill>'
        f'<a:effectLst/></p:bgPr></p:bg>'))


def _style(run, size, bold, color, shadow=False, font=FONT):
    run.font.size, run.font.bold = Pt(size), bold
    run.font.color.rgb = RGBColor.from_string(color)
    rpr = run._r.get_or_add_rPr()
    if shadow:  # 사진 위 흰 글자가 묻히지 않게
        rpr.find(f"{{{A}}}solidFill").addnext(etree.fromstring(
            f'<a:effectLst xmlns:a="{A}"><a:outerShdw blurRad="76200" dist="25400" dir="5400000" algn="t" '
            f'rotWithShape="0"><a:srgbClr val="0B2A3F"><a:alpha val="60000"/></a:srgbClr></a:outerShdw></a:effectLst>'))
    for tag in ("latin", "ea"):
        etree.SubElement(rpr, f"{{{A}}}{tag}").set("typeface", font)


def _textbox(slide, name, x, y, w, h, anchor):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tb.name = name
    tb.text_frame.word_wrap, tb.text_frame.vertical_anchor = True, anchor
    return tb.text_frame


def title_glyphs(title: str) -> list:
    """제목 → [(글자, 크기 비율, 내림, 왼쪽 위치)] (내림·위치는 em 단위).
    글자 순번대로 RHYTHM을 돌려 크기·높이를 조금씩 달리하고, 낱말 끝 조사는 작게 줄여 아래 끝을 맞춘다."""
    from title import PARTICLES

    out, x, k = [], 0.0, 0
    for word in title.split():
        part = next((p for p in PARTICLES if word.endswith(p) and len(word) > len(p)), "")
        for i, ch in enumerate(word):
            scale, dy = RHYTHM[k % len(RHYTHM)]
            k += 1
            if i >= len(word) - len(part):
                dy += 1 - PARTICLE_SCALE  # 작아진 만큼 내려서 옆 글자와 아래를 맞춘다
                scale = PARTICLE_SCALE
            if out:
                x += out[-1][1] * TITLE_ADVANCE + (TITLE_WORD_GAP if i == 0 else 0)
            out.append((ch, scale, dy, x))
    return out


@lru_cache(None)
def _batang():
    path = FONT_DIR / "batang.ttc"
    return ImageFont.truetype(str(path), 1000, index=0) if path.exists() else None


@lru_cache(None)
def ink_span(ch: str) -> tuple:
    """바탕 글자 윤곽의 (왼쪽 끝, 오른쪽 끝)(em). 글자마다 다르다('여'는 일찍 끝남). 글꼴 파일이 없으면 (0.07, 0.92).
    getbbox는 글자 폭을 돌려주므로 실제로 그려서 잰다."""
    f = _batang()
    if f is None:
        return 0.07, 0.92
    im = Image.new("L", (1400, 1400))
    ImageDraw.Draw(im).text((0, 0), ch, font=f, fill=255)
    box = im.getbbox()
    return (box[0] / 1000, box[2] / 1000) if box else (0.07, 0.92)


def _title_slide(prs, img, title):
    """사진 위: 한글 제목만 윤곽 기준 가로 정가운데에 둔다. 글자마다 크기와 높이를 조금씩 달리한다."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(s, img)
    em = Pt(TITLE_EM_PT)
    glyphs = title_glyphs(title)
    (first_ch, first_scale, _, _), (last_ch, last_scale, _, last_x) = glyphs[0], glyphs[-1]
    ink_l = first_scale * ink_span(first_ch)[0]  # 첫 글자는 x=0
    ink_r = last_x + last_scale * ink_span(last_ch)[1]
    left, top = W / 2 - (ink_l + ink_r) / 2 * em, Cm(TITLE_TOP_CM)  # 글자 상자가 아니라 윤곽이 정가운데
    for k, (ch, scale, dy, x) in enumerate(glyphs):
        tb = s.shapes.add_textbox(int(left + x * em), int(top + dy * em), int(scale * em * 1.1),
                                  int(scale * em * TITLE_BOX_H))
        tb.name = f"제목글자 {k + 1}"
        tf = tb.text_frame
        tf.word_wrap = False
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        r = tf.paragraphs[0].add_run()
        r.text = ch
        _style(r, TITLE_EM_PT * scale, False, "FFFFFF", shadow=True, font=TITLE_FONT)


def _content_slide(prs, img, label, blocks):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(s, img)
    r = _textbox(s, "구분", Cm(1.4), Cm(0.6), Cm(28), Cm(1.6), MSO_ANCHOR.MIDDLE).paragraphs[0].add_run()
    r.text = label
    _style(r, LABEL_PT, True, "FFFFFF", shadow=True)

    panel = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Cm(1.2), Cm(2.5), Cm(31.47), Cm(15.7))
    panel.name = "판"
    panel.adjustments[0] = 0.04
    panel.line.fill.background()
    panel.fill.solid()
    panel.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    # 86%였을 때 물방울 무늬가 글자 뒤로 비쳐 대비를 깎았다(위원회 2026-11-29)
    panel.fill._xPr.find(f"{{{A}}}solidFill/{{{A}}}srgbClr").append(
        etree.fromstring(f'<a:alpha xmlns:a="{A}" val="96000"/>'))
    panel.shadow.inherit = False

    size, spacing = fit(blocks)
    tf = _textbox(s, "본문", *BOX, MSO_ANCHOR.MIDDLE)
    for k, (role, paras) in enumerate(layout(blocks, size, spacing)[0]):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        if k:
            p.space_before = Pt(BLOCK_GAP_PT)
        r = p.add_run()
        r.text = role
        _style(r, ROLE_PT, True, "2A6F97" if role == LEAD else "B5651D")
        for lines in paras:
            q = tf.add_paragraph()
            q.line_spacing, q.space_before = spacing, Pt(LINE_GAP_PT)
            for n, line in enumerate(lines):
                if n:
                    q.add_line_break()
                r = q.add_run()
                r.text = line
                _style(r, size, role != LEAD, LEAD_COLOR if role == LEAD else ANSWER_COLOR)


def _repo_path(p: str) -> Path:
    return REPO / p if (REPO / p).exists() else Path(p)


def _generated(spec: dict, pages: list, out: Path, tmp: Path) -> Path:
    """제목 장·내용 장을 python-pptx로 만든다."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(W), Emu(H)
    img = crop_16_9(_repo_path(spec["배경"]), tmp / "bg.jpg")
    for page in pages:
        if "제목" in page:
            _title_slide(prs, img, page["제목"])
        else:
            _content_slide(prs, img, page["구분"], page["묶음"])
    prs.save(str(out))
    return out


def _borrowed(page: dict, out: Path, tmp: Path, hymn_dir) -> Path:
    """{"파일": pptx, "장": [..]} 또는 {"찬송": 번호, "장": [..]}의 장만 남겨 16:9 테마 크기로 맞춘 사본."""
    import insert
    from assemble import HYMN_DIR, extract_slides, hymn_source  # assemble이 이 모듈을 부르므로 여기서 가져온다

    src = hymn_source(page["찬송"], hymn_dir or HYMN_DIR) if "찬송" in page else _repo_path(page["파일"])
    if src is None or not Path(src).exists():
        raise SystemExit(f"섹션 재료 파일이 없습니다: {page}")
    full = Path(insert.convert_to_pptx(str(src), str(tmp)))
    numbers = page.get("장") or list(range(1, len(Presentation(str(full)).slides) + 1))
    extract_slides(full, numbers, out)
    insert.fit_slide_size(str(out), W, H)
    return out


def make_section(spec_path: Path, out_path: Path | None = None, hymn_dir: Path | None = None) -> Path:
    """`장`이 제목·내용 장뿐이면 그대로 만들고, 다른 PPT(`파일`)나 찬송(`찬송`)의 장이 섞이면 순서대로 합친다."""
    import insert
    import slides

    spec_path = Path(spec_path)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    out_path = Path(out_path) if out_path else spec_path.with_suffix(".pptx")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pages = spec["장"]
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        if not any("파일" in p or "찬송" in p for p in pages):
            return _generated(spec, pages, out_path, tmp)
        parts, run = [], []
        for page in pages + [None]:  # None: 마지막 묶음을 내보내는 표시
            if page is not None and "파일" not in page and "찬송" not in page:
                run.append(page)
                continue
            if run:
                parts.append(_generated(spec, run, tmp / f"부분_{len(parts)}.pptx", tmp))
                run = []
            if page is not None:
                parts.append(_borrowed(page, tmp / f"부분_{len(parts)}.pptx", tmp, hymn_dir))
        # 빈 장 하나를 섹션에 넣어 두고 그 자리를 부분들로 바꾼다(새 장이 실제 빈 레이아웃을 쓰게)
        name = out_path.stem.removeprefix("섹션-")
        base = Presentation()
        base.slide_width, base.slide_height = Emu(W), Emu(H)
        base.slides.add_slide(base.slide_layouts[6])
        slides.set_sections(base, [(name, 1)])
        base.save(str(out_path))
        insert.replace_section_zip(str(out_path), name, [str(p) for p in parts], str(tmp))
    return out_path
