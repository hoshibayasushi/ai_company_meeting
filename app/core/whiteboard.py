from __future__ import annotations

import re
from typing import Dict, List, Tuple

SECTION_HEAD = "## 社長指示"

# Canonical whiteboard section order (must stay stable)
SECTION_TITLES: List[str] = [
    "社長指示",
    "議案",
    "論点メモ",
    "決定事項",
    "未決/リスク",
    "次アクション",
]

def split_president_section(wb: str) -> Tuple[str, str]:
    if SECTION_HEAD not in wb:
        return ("", wb)
    pattern = r"(##\s*社長指示\s*\n.*?)(?=\n##\s|\Z)"
    m = re.search(pattern, wb, flags=re.DOTALL)
    if not m:
        return ("", wb)
    pres = m.group(1).rstrip() + "\n"
    rest = wb.replace(m.group(1), "", 1).lstrip("\n")
    return pres, rest

def lock_president_section(original_wb: str, new_wb: str) -> str:
    orig_pres, _ = split_president_section(original_wb)
    if not orig_pres:
        return new_wb
    _, new_rest = split_president_section(new_wb)
    if not new_rest.startswith("## "):
        return orig_pres + "\n" + new_wb
    return orig_pres + "\n" + new_rest


def _normalize_headings(wb: str) -> str:
    """Normalize headings like '# 社長指示' or '### 議案' to '## <title>'."""
    out = wb.replace("\r\n", "\n").replace("\r", "\n")
    for title in SECTION_TITLES:
        # Replace any markdown heading level for this title with canonical '##'
        out = re.sub(
            rf"^\s*#+\s*{re.escape(title)}\s*$",
            f"## {title}",
            out,
            flags=re.MULTILINE,
        )
    return out


def _parse_sections(wb: str) -> Dict[str, str]:
    """Parse canonical '## <title>' sections. If duplicated, the first wins."""
    wb = _normalize_headings(wb)
    # Split on headings
    pattern = r"^##\s+(.+?)\s*$"
    matches = list(re.finditer(pattern, wb, flags=re.MULTILINE))
    sections: Dict[str, str] = {}

    if not matches:
        return sections

    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(wb)
        body = wb[start:end].strip("\n")
        if title in SECTION_TITLES and title not in sections:
            sections[title] = body.strip() + ("\n" if body.strip() else "")
    return sections


def normalize_whiteboard(wb: str) -> str:
    """Return a canonical, well-formed whiteboard markdown.

    - Ensures required sections exist exactly once in fixed order.
    - Normalizes headings.
    - Drops unknown headings/sections.
    """
    sections = _parse_sections(wb)
    parts: List[str] = []
    for title in SECTION_TITLES:
        body = sections.get(title, "")
        parts.append(f"## {title}\n{body.strip()}\n")
        parts.append("\n")
    return "".join(parts).rstrip() + "\n"


def apply_chair_whiteboard_update(original_wb: str, candidate_wb: str) -> str:
    """Apply a candidate update safely.

    1) Normalize candidate format
    2) Lock the president section content to the original
    3) Normalize again to remove duplicates introduced by locking

    If candidate is too malformed, fall back to original.
    """
    try:
        normalized = normalize_whiteboard(candidate_wb)
        locked = lock_president_section(original_wb, normalized)
        final = normalize_whiteboard(locked)
        # Safety: ensure the president section exists
        if SECTION_HEAD not in final:
            return original_wb
        return final
    except Exception:
        return original_wb

def build_init_whiteboard(president_instruction: str, agenda_lines: List[str]) -> str:
    agenda = "\n".join([f"- {a.strip()}" for a in agenda_lines if a and a.strip()]) or "- "
    wb = f"""## 社長指示
{president_instruction.strip()}

## 議案
{agenda}

## 論点メモ
- 

## 決定事項
- 

## 未決/リスク
- 

## 次アクション
- 
"""
    return wb
