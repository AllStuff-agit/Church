"""구조 템플릿(예배 순서 txt) 읽기."""
from dataclasses import dataclass
from pathlib import Path

THEME_KINDS = ("대기", "사도신경", "교독문", "참회기도", "본문표지", "말씀구절", "소식", "축도", "엔딩")
INSERT_KINDS = ("준비찬양", "찬송", "섹션")  # 섹션: 2_템플릿/섹션/섹션-이름.pptx를 통째로 끼움(세례식 등)
# 그 밖의 이름(입당예배의 기도·축사 등)은 테마에 같은 이름의 섹션이 있으면 그 장들을 그대로 넣는다. 없으면 조립 전 점검이 알린다.


@dataclass
class Item:
    kind: str
    arg: str | None


def parse_structure(path: Path) -> list:
    items = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts:
            items.append(Item(parts[0], " ".join(parts[1:]) or None))
    return items
