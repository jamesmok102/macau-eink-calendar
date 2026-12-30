#!/usr/bin/env python3
"""
Macau SAR E-Ink Calendar Renderer for Seeed Studio reTerminal E1001 (800x480).

Supports:
- 4-level grayscale (mode="gray") and crisp pure 1-bit B&W (mode="1bit")
- Full-cell black mandatory holidays with 1px white separators between adjacent blocks
- Thick-bordered general public holidays, shaded civil servant comp days, dashed half-day exemptions
- White weekday header with thick bottom divider (no color clash with row-1 holidays)
- Auto "今日" corner badge, holiday countdown card, next-month preview, legend & footer
- Single PNG export or full GitHub Pages static bundle (--build-site docs)
"""

from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple
try:
    from zoneinfo import ZoneInfo

    MACAU_TZ = ZoneInfo("Asia/Macau")
except Exception:
    MACAU_TZ = dt.timezone(dt.timedelta(hours=8))

from PIL import Image, ImageDraw, ImageFont

WIDTH = 800
HEIGHT = 480

EN_MONTHS = [
    "",
    "JANUARY",
    "FEBRUARY",
    "MARCH",
    "APRIL",
    "MAY",
    "JUNE",
    "JULY",
    "AUGUST",
    "SEPTEMBER",
    "OCTOBER",
    "NOVEMBER",
    "DECEMBER",
]

ZH_WEEKDAYS_SUN = ["日", "一", "二", "三", "四", "五", "六"]
# Python weekday(): Monday=0 .. Sunday=6
ZH_WEEKDAYS_PY = ["一", "二", "三", "四", "五", "六", "日"]


def find_cjk_font(bold: bool = False) -> Tuple[str, int]:
    """Locate a Traditional Chinese / HK CJK font across Linux (GitHub Actions) and Windows."""
    if bold:
        candidates = [
            # Windows (crisp dedicated bold)
            (r"C:\Windows\Fonts\msjhbd.ttc", 0),
            (r"C:\Windows\Fonts\NotoSansHK-VF.ttf", 0),
            (r"C:\Windows\Fonts\NotoSansTC-VF.ttf", 0),
            # Linux Noto CJK (Ubuntu / Debian fonts-noto-cjk)
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", None),
            ("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc", None),
            ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", None),
            ("/usr/share/fonts/opentype/noto/NotoSansTC-Bold.otf", 0),
            ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
            # macOS
            ("/System/Library/Fonts/PingFang.ttc", 0),
        ]
    else:
        candidates = [
            # Windows
            (r"C:\Windows\Fonts\msjh.ttc", 0),
            (r"C:\Windows\Fonts\NotoSansHK-VF.ttf", 0),
            (r"C:\Windows\Fonts\NotoSansTC-VF.ttf", 0),
            # Linux Noto CJK
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", None),
            ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", None),
            ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", None),
            ("/usr/share/fonts/opentype/noto/NotoSansTC-Regular.otf", 0),
            ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
            # macOS
            ("/System/Library/Fonts/PingFang.ttc", 0),
        ]

    for path, preferred_idx in candidates:
        if not os.path.exists(path):
            continue
        if preferred_idx is not None:
            return path, preferred_idx
        # Auto-pick TC or HK face inside NotoSansCJK*.ttc
        chosen = 0
        for idx in range(6):
            try:
                f = ImageFont.truetype(path, 20, index=idx)
                family = " ".join(f.getname()).upper()
                if "HK" in family or "TC" in family:
                    chosen = idx
                    break
            except Exception:
                break
        return path, chosen

    raise FileNotFoundError(
        "No Traditional Chinese CJK font found. On Ubuntu install `fonts-noto-cjk`."
    )


class FontSet:
    def __init__(self) -> None:
        self.reg_path, self.reg_idx = find_cjk_font(bold=False)
        self.bold_path, self.bold_idx = find_cjk_font(bold=True)
        self._cache: Dict[Tuple[bool, int], ImageFont.FreeTypeFont] = {}

    def get(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (bold, size)
        if key not in self._cache:
            path = self.bold_path if bold else self.reg_path
            idx = self.bold_idx if bold else self.reg_idx
            font = ImageFont.truetype(path, size, index=idx)
            # If using a variable font (e.g. NotoSansTC-VF.ttf), try setting weight axis
            if bold and "VF" in os.path.basename(path).upper():
                try:
                    font.set_variation_by_axes([700])
                except Exception:
                    pass
            self._cache[key] = font
        return self._cache[key]


def load_holidays(json_path: Path) -> Dict[str, dict]:
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("holidays", {})


def shift_month(year: int, month: int, offset: int) -> Tuple[int, int]:
    total = year * 12 + (month - 1) + offset
    return total // 12, (total % 12) + 1


def draw_dashed_rect(
    draw: ImageDraw.ImageDraw,
    box: Tuple[int, int, int, int],
    color: int,
    width: int = 2,
    dash: int = 5,
    gap: int = 4,
) -> None:
    x0, y0, x1, y1 = box
    # Top & bottom edges
    x = x0
    while x <= x1:
        end_x = min(x + dash - 1, x1)
        draw.line([(x, y0), (end_x, y0)], fill=color, width=width)
        draw.line([(x, y1), (end_x, y1)], fill=color, width=width)
        x += dash + gap
    # Left & right edges
    y = y0
    while y <= y1:
        end_y = min(y + dash - 1, y1)
        draw.line([(x0, y), (x0, end_y)], fill=color, width=width)
        draw.line([(x1, y), (x1, end_y)], fill=color, width=width)
        y += dash + gap


def draw_stipple_rect(
    draw: ImageDraw.ImageDraw,
    box: Tuple[int, int, int, int],
    step: int = 4,
    dot_color: int = 0,
) -> None:
    """Clean e-ink friendly dot pattern for 1-bit mode shaded cells."""
    x0, y0, x1, y1 = box
    draw.rectangle([x0, y0, x1, y1], fill=255)
    for y in range(y0 + 1, y1, step):
        offset = (step // 2) if ((y - y0) // step) % 2 else 0
        for x in range(x0 + 1 + offset, x1, step):
            draw.point((x, y), fill=dot_color)


def draw_type_icon(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    size: int,
    htype: str,
    is_1bit: bool,
) -> None:
    """Draw a tiny crisp visual marker matching each holiday type."""
    box = (x, y, x + size, y + size)
    if htype == "mandatory":
        draw.rectangle(box, fill=0)
    elif htype == "public":
        draw.rectangle(box, fill=255, outline=0, width=2)
    elif htype == "comp":
        if is_1bit:
            draw_stipple_rect(draw, box, step=3, dot_color=0)
            draw.rectangle(box, outline=0, width=1)
        else:
            draw.rectangle(box, fill=210, outline=85, width=1)
    elif htype == "exempt":
        draw.rectangle(box, fill=255)
        draw_dashed_rect(draw, box, color=0, width=1, dash=2, gap=2)


def get_month_holidays(
    holidays: Dict[str, dict], year: int, month: int
) -> List[Tuple[dt.date, dict]]:
    prefix = f"{year:04d}-{month:02d}-"
    items: List[Tuple[dt.date, dict]] = []
    for ds, info in sorted(holidays.items()):
        if ds.startswith(prefix):
            items.append((dt.date.fromisoformat(ds), info))
    return items


def find_next_public_holiday(
    holidays: Dict[str, dict], ref_date: dt.date
) -> Optional[Tuple[dt.date, dict, int]]:
    """Find next Macau public holiday (mandatory or public) strictly after ref_date."""
    candidates: List[Tuple[dt.date, dict]] = []
    for ds, info in sorted(holidays.items()):
        if info.get("type") not in ("mandatory", "public"):
            continue
        d = dt.date.fromisoformat(ds)
        if d > ref_date:
            candidates.append((d, info))
    if not candidates:
        return None
    next_d, next_info = candidates[0]
    return next_d, next_info, (next_d - ref_date).days


def text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> Tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def truncate_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> str:
    w, _ = text_size(draw, text, font)
    if w <= max_width:
        return text
    ellipsis = "…"
    cur = text
    while len(cur) > 1:
        cur = cur[:-1]
        tw, _ = text_size(draw, cur + ellipsis, font)
        if tw <= max_width:
            return cur + ellipsis
    return cur


def render_calendar(
    holidays: Dict[str, dict],
    target_year: int,
    target_month: int,
    today: Optional[dt.date] = None,
    mode: str = "gray",
    temp: Optional[str] = None,
    hum: Optional[str] = None,
    bat: Optional[str] = None,
    fonts: Optional[FontSet] = None,
    updated_label: Optional[str] = None,
) -> Image.Image:
    """Render an 800x480 e-ink Macau calendar image."""
    is_1bit = mode == "1bit"
    fonts = fonts or FontSet()

    # Palette (8-bit grayscale L mode; thresholded cleanly to 1-bit at the end if is_1bit)
    C_WHITE = 255
    C_BLACK = 0
    C_DARK = 0 if is_1bit else 70
    C_MUTED = 0 if is_1bit else 115
    C_GRID = 0 if is_1bit else 175
    C_WKND_HDR = 255 if is_1bit else 235
    C_COMP_BG = 255 if is_1bit else 218

    img = Image.new("L", (WIDTH, HEIGHT), C_WHITE)
    draw = ImageDraw.Draw(img)
    if is_1bit:
        # Native crisp 1-bit bitmap glyph rendering (zero anti-alias stroke dropouts)
        draw.fontmode = "1"

    # ------------------------------------------------------------------
    # Layout coordinates
    # ------------------------------------------------------------------
    LEFT_X = 16
    COL_W = 74  # 7 * 74 = 518 px exact
    GRID_W = COL_W * 7
    GRID_RIGHT = LEFT_X + GRID_W  # 534

    HDR_TOP = 12
    TABLE_TOP = 48
    WK_H = 30
    CELLS_TOP = TABLE_TOP + WK_H  # 78

    RIGHT_X = 550
    RIGHT_W = WIDTH - RIGHT_X - 16  # 234 px
    RIGHT_END = RIGHT_X + RIGHT_W  # 784

    # ------------------------------------------------------------------
    # Top Left Title Bar
    # ------------------------------------------------------------------
    title_text = f"{target_year}年{target_month}月 · {EN_MONTHS[target_month]}"
    f_title = fonts.get(22, bold=True)
    draw.text((LEFT_X, HDR_TOP + 2), title_text, fill=C_BLACK, font=f_title)

    sub_text = "澳門特別行政區公眾假期"
    f_sub = fonts.get(12, bold=False)
    sw, sh = text_size(draw, sub_text, f_sub)
    draw.text((GRID_RIGHT - sw, HDR_TOP + 12), sub_text, fill=C_MUTED, font=f_sub)

    # ------------------------------------------------------------------
    # Calendar Matrix (Sunday first)
    # ------------------------------------------------------------------
    cal = calendar.Calendar(firstweekday=calendar.SUNDAY)
    weeks = cal.monthdatescalendar(target_year, target_month)
    num_rows = len(weeks)  # 5 or 6
    # Use clean exact row height
    row_h = 77 if num_rows == 5 else 64
    table_bottom = CELLS_TOP + num_rows * row_h  # 463 (5 rows) or 462 (6 rows)

    # Weekday Header Row (White background, subtle light tint for Sun/Sat in gray mode)
    f_wk = fonts.get(15, bold=True)
    for col, label in enumerate(ZH_WEEKDAYS_SUN):
        cx0 = LEFT_X + col * COL_W
        cx1 = cx0 + COL_W
        bg = C_WKND_HDR if col in (0, 6) else C_WHITE
        draw.rectangle([cx0, TABLE_TOP, cx1, CELLS_TOP], fill=bg)
        tw, th = text_size(draw, label, f_wk)
        draw.text(
            (cx0 + (COL_W - tw) // 2, TABLE_TOP + (WK_H - th) // 2 - 2),
            label,
            fill=C_BLACK,
            font=f_wk,
        )

    # Pre-index grid date types for adjacent mandatory separator detection
    cell_types: Dict[Tuple[int, int], Optional[str]] = {}
    for r, week in enumerate(weeks):
        for c, d in enumerate(week):
            if d.month == target_month:
                info = holidays.get(d.isoformat())
                cell_types[(r, c)] = info["type"] if info else None
            else:
                cell_types[(r, c)] = None

    # Draw Day Cells
    f_day = fonts.get(20 if num_rows == 5 else 18, bold=True)
    f_short = fonts.get(12 if num_rows == 5 else 11, bold=False)
    f_short_bold = fonts.get(12 if num_rows == 5 else 11, bold=True)
    f_today = fonts.get(10, bold=True)

    for r, week in enumerate(weeks):
        for c, d in enumerate(week):
            x0 = LEFT_X + c * COL_W
            y0 = CELLS_TOP + r * row_h
            x1 = x0 + COL_W
            y1 = y0 + row_h

            if d.month != target_month:
                # Out-of-month empty cell (clean white, keeps e-ink airy)
                draw.rectangle([x0, y0, x1, y1], fill=C_WHITE)
                continue

            ds = d.isoformat()
            info = holidays.get(ds)
            htype = info["type"] if info else None
            short_name = info.get("short", "") if info else ""
            is_today = today is not None and d == today

            # Cell background & border styling by holiday type
            if htype == "mandatory":
                # Full-cell solid black fill
                draw.rectangle([x0, y0, x1, y1], fill=C_BLACK)
                day_color = C_WHITE
                label_color = C_WHITE
                label_font = f_short_bold
            elif htype == "public":
                draw.rectangle([x0, y0, x1, y1], fill=C_WHITE)
                # Thick black frame inset cleanly inside cell
                draw.rectangle([x0 + 2, y0 + 2, x1 - 2, y1 - 2], outline=C_BLACK, width=3)
                day_color = C_BLACK
                label_color = C_BLACK
                label_font = f_short_bold
            elif htype == "comp":
                if is_1bit:
                    draw_stipple_rect(draw, (x0 + 1, y0 + 1, x1 - 1, y1 - 1), step=4, dot_color=0)
                else:
                    draw.rectangle([x0, y0, x1, y1], fill=C_COMP_BG)
                day_color = C_BLACK
                label_color = C_DARK
                label_font = f_short
            elif htype == "exempt":
                draw.rectangle([x0, y0, x1, y1], fill=C_WHITE)
                draw_dashed_rect(
                    draw, (x0 + 3, y0 + 3, x1 - 3, y1 - 3), color=C_BLACK, width=2, dash=5, gap=3
                )
                day_color = C_BLACK
                label_color = C_DARK
                label_font = f_short
            else:
                draw.rectangle([x0, y0, x1, y1], fill=C_WHITE)
                day_color = C_BLACK
                label_color = C_MUTED
                label_font = f_short

            # Day number (top-left)
            day_str = str(d.day)
            if is_1bit and htype == "comp":
                dw, dh = text_size(draw, day_str, f_day)
                draw.rectangle([x0 + 5, y0 + 4, x0 + 11 + dw, y0 + 10 + dh], fill=C_WHITE)
            draw.text((x0 + 8, y0 + 5), day_str, fill=day_color, font=f_day)

            # Holiday short label (bottom-left)
            if short_name:
                lw, lh = text_size(draw, short_name, label_font)
                ly = y1 - lh - (8 if num_rows == 5 else 6)
                if is_1bit and htype == "comp":
                    draw.rectangle([x0 + 6, ly - 1, x0 + 10 + lw, ly + lh + 2], fill=C_WHITE)
                draw.text((x0 + 8, ly), short_name, fill=label_color, font=label_font)

            # Today badge ("今日" top-right)
            if is_today:
                badge_text = "今日"
                bw, bh = text_size(draw, badge_text, f_today)
                pad_x, pad_y = 4, 2
                bx1 = x1 - 5
                by0 = y0 + 5
                bx0 = bx1 - bw - pad_x * 2
                by1 = by0 + bh + pad_y * 2 + 1
                if htype == "mandatory":
                    draw.rectangle([bx0, by0, bx1, by1], fill=C_WHITE)
                    draw.text((bx0 + pad_x, by0 + pad_y - 1), badge_text, fill=C_BLACK, font=f_today)
                else:
                    draw.rectangle([bx0, by0, bx1, by1], fill=C_BLACK)
                    draw.text((bx0 + pad_x, by0 + pad_y - 1), badge_text, fill=C_WHITE, font=f_today)

    # Draw grid lines cleanly ON TOP of backgrounds (preserving mandatory 1px white separators!)
    # Vertical grid lines
    for c in range(1, 7):
        gx = LEFT_X + c * COL_W
        # Header divider
        draw.line([(gx, TABLE_TOP), (gx, CELLS_TOP)], fill=C_GRID, width=1)
        # Per-row vertical segments
        for r in range(num_rows):
            gy0 = CELLS_TOP + r * row_h
            gy1 = gy0 + row_h
            left_m = cell_types[(r, c - 1)] == "mandatory"
            right_m = cell_types[(r, c)] == "mandatory"
            if left_m and right_m:
                # 1px crisp white separator between adjacent black mandatory cells
                draw.line([(gx, gy0 + 1), (gx, gy1 - 1)], fill=C_WHITE, width=1)
            elif not left_m and not right_m:
                draw.line([(gx, gy0), (gx, gy1)], fill=C_GRID, width=1)

    # Horizontal grid lines
    for r in range(1, num_rows):
        gy = CELLS_TOP + r * row_h
        for c in range(7):
            gx0 = LEFT_X + c * COL_W
            gx1 = gx0 + COL_W
            top_m = cell_types[(r - 1, c)] == "mandatory"
            bot_m = cell_types[(r, c)] == "mandatory"
            if top_m and bot_m:
                draw.line([(gx0 + 1, gy), (gx1 - 1, gy)], fill=C_WHITE, width=1)
            elif not top_m and not bot_m:
                draw.line([(gx0, gy), (gx1, gy)], fill=C_GRID, width=1)

    # Thick black separator below weekday header (guarantees zero clash with row 1)
    draw.line([(LEFT_X, CELLS_TOP), (GRID_RIGHT, CELLS_TOP)], fill=C_BLACK, width=3)
    # 1px white hair-line right below header if row-0 cell is mandatory so it breathes visually
    for c in range(7):
        if cell_types[(0, c)] == "mandatory":
            gx0 = LEFT_X + c * COL_W
            draw.line([(gx0 + 1, CELLS_TOP + 2), (gx0 + COL_W - 1, CELLS_TOP + 2)], fill=C_WHITE, width=1)

    # Outer table border
    draw.rectangle([LEFT_X, TABLE_TOP, GRID_RIGHT, table_bottom], outline=C_BLACK, width=1)

    # ------------------------------------------------------------------
    # Right Info Panel
    # ------------------------------------------------------------------
    f_sec = fonts.get(14, bold=True)
    f_sec_sm = fonts.get(12, bold=True)
    f_item = fonts.get(12, bold=False)
    f_item_sm = fonts.get(11, bold=False)
    f_tiny = fonts.get(11 if is_1bit else 10, bold=False)
    f_card_hdr = fonts.get(11, bold=True if is_1bit else False)

    # 1. 本月澳門假期
    cur_y = 14
    draw.text((RIGHT_X, cur_y), "本月澳門假期", fill=C_BLACK, font=f_sec)
    cur_y += 22
    draw.line([(RIGHT_X, cur_y), (RIGHT_END, cur_y)], fill=C_BLACK, width=2)
    cur_y += 8

    month_holidays = get_month_holidays(holidays, target_year, target_month)
    if not month_holidays:
        draw.text((RIGHT_X, cur_y + 4), "本月無澳門公眾假期", fill=C_MUTED, font=f_item)
        cur_y += 28
    else:
        compact = len(month_holidays) >= 7
        item_font = f_item_sm if compact else f_item
        step_y = 18 if compact else 20
        icon_sz = 8
        for d, info in month_holidays:
            wk = ZH_WEEKDAYS_PY[d.weekday()]
            draw_type_icon(draw, RIGHT_X + 1, cur_y + 4, icon_sz, info["type"], is_1bit)
            line = f"{d.month}/{d.day}({wk}) {info['name']}"
            line = truncate_text(draw, line, item_font, RIGHT_W - 16)
            draw.text((RIGHT_X + 15, cur_y), line, fill=C_BLACK, font=item_font)
            cur_y += step_y

    # 2. 今日提示 / 下個假期倒數卡片
    # Reference date for countdown: today if provided, else first day of displayed month
    ref_date = today if today is not None else dt.date(target_year, target_month, 1)
    ref_info = holidays.get(ref_date.isoformat()) if today is not None else None

    card_y0 = max(cur_y + 12, 118)
    card_y0 = min(card_y0, 190)
    card_h = 56
    card_y1 = card_y0 + card_h

    if ref_info is not None:
        # Solid black highlight card when today is a Macau holiday!
        draw.rectangle([RIGHT_X, card_y0, RIGHT_END, card_y1], fill=C_BLACK)
        tag_map = {
            "mandatory": "今日為澳門強制性假日",
            "public": "今日為澳門公眾假期",
            "comp": "今日為公務員補假日",
            "exempt": "今日下午豁免上班",
        }
        tag = tag_map.get(ref_info["type"], "今日澳門假期")
        draw.text((RIGHT_X + 10, card_y0 + 7), tag, fill=C_WHITE, font=f_card_hdr)
        f_banner = fonts.get(16, bold=True)
        banner_name = truncate_text(draw, ref_info["name"], f_banner, RIGHT_W - 20)
        draw.text((RIGHT_X + 10, card_y0 + 26), banner_name, fill=C_WHITE, font=f_banner)
    else:
        nxt = find_next_public_holiday(holidays, ref_date)
        draw.rectangle([RIGHT_X, card_y0, RIGHT_END, card_y1], fill=C_WHITE, outline=C_BLACK, width=2)
        # Dark top strip
        draw.rectangle([RIGHT_X, card_y0, RIGHT_END, card_y0 + 22], fill=C_BLACK)
        if nxt:
            nd, ninfo, days_left = nxt
            wk = ZH_WEEKDAYS_PY[nd.weekday()]
            draw.text((RIGHT_X + 8, card_y0 + 4), "距離下個澳門公眾假期", fill=C_WHITE, font=f_card_hdr)
            f_cnt = fonts.get(15, bold=True)
            cnt_txt = f"還有 {days_left} 天"
            cw, _ = text_size(draw, cnt_txt, f_cnt)
            draw.text((RIGHT_X + 8, card_y0 + 29), cnt_txt, fill=C_BLACK, font=f_cnt)
            nxt_txt = f"{nd.month}/{nd.day}({wk}) {ninfo['short']}"
            nxt_txt = truncate_text(draw, nxt_txt, f_item_sm, RIGHT_W - cw - 22)
            draw.text((RIGHT_X + 14 + cw, card_y0 + 32), nxt_txt, fill=C_DARK, font=f_item_sm)
        else:
            draw.text((RIGHT_X + 8, card_y0 + 4), "假期資料提示", fill=C_WHITE, font=f_card_hdr)
            draw.text((RIGHT_X + 8, card_y0 + 30), "請更新下年度假期 JSON", fill=C_DARK, font=f_item_sm)

    # 3. 下月預告
    next_y, next_m = shift_month(target_year, target_month, 1)
    next_holidays = get_month_holidays(holidays, next_y, next_m)

    prev_y0 = card_y1 + 12
    draw.text((RIGHT_X, prev_y0), f"下月預告 ({next_m}月)", fill=C_BLACK, font=f_sec_sm)
    prev_y = prev_y0 + 19

    legend_top = 392
    max_prev_y = legend_top - 6
    if not next_holidays:
        draw.text((RIGHT_X, prev_y + 2), "下月無澳門公眾假期", fill=C_MUTED, font=f_item_sm)
    else:
        avail_h = max_prev_y - prev_y
        n_count = len(next_holidays)
        row_step = min(17, max(15, avail_h // max(n_count, 1)))
        for idx, (d, info) in enumerate(next_holidays):
            if prev_y + 13 > max_prev_y:
                rem = n_count - idx
                if rem > 0:
                    draw.text((RIGHT_X, prev_y - 1), f"… 另有 {rem} 項假期", fill=C_MUTED, font=f_tiny)
                break
            wk = ZH_WEEKDAYS_PY[d.weekday()]
            draw_type_icon(draw, RIGHT_X + 1, prev_y + 4, 7, info["type"], is_1bit)
            line = f"{d.month}/{d.day}({wk}) {info['name']}"
            line = truncate_text(draw, line, f_item_sm, RIGHT_W - 14)
            draw.text((RIGHT_X + 13, prev_y), line, fill=C_DARK, font=f_item_sm)
            prev_y += row_step

    # 4. 圖例說明 (anchored cleanly at bottom right)
    legend_bot = 442
    draw.rectangle([RIGHT_X, legend_top, RIGHT_END, legend_bot], fill=C_WHITE, outline=C_GRID, width=1)
    legend_items = [
        ("mandatory", "強制性假日", 0, 0),
        ("public", "一般公眾假期", 1, 0),
        ("comp", "公務員補假", 0, 1),
        ("exempt", "豁免上班下午", 1, 1),
    ]
    half_w = RIGHT_W // 2
    for htype, label, col_i, row_i in legend_items:
        lx = RIGHT_X + 8 + col_i * half_w
        ly = legend_top + 9 + row_i * 20
        draw_type_icon(draw, lx, ly + 3, 9, htype, is_1bit)
        draw.text((lx + 14, ly), label, fill=C_BLACK, font=f_tiny)

    # 5. 底部狀態欄
    footer_y = 450
    if temp or hum or bat:
        parts = ["E1001"]
        if temp:
            parts.append(f"{temp}°C")
        if hum:
            parts.append(f"{hum}%")
        if bat:
            parts.append(f"電量 {bat}%")
        footer_text = " | ".join(parts)
    else:
        stamp = updated_label or (today.isoformat() if today else f"{target_year}-{target_month:02d}")
        footer_text = f"reTerminal E1001 · 澳門時間 {stamp}"

    footer_text = truncate_text(draw, footer_text, f_tiny, RIGHT_W)
    draw.text((RIGHT_X, footer_y), footer_text, fill=C_MUTED, font=f_tiny)

    if is_1bit:
        # Crisp threshold without noisy Floyd-Steinberg speckles on text
        img = img.point(lambda p: 0 if p < 150 else 255, mode="1")

    return img


def build_site(
    out_dir: Path,
    holidays: Dict[str, dict],
    today: dt.date,
    fonts: FontSet,
    temp: Optional[str] = None,
    hum: Optional[str] = None,
    bat: Optional[str] = None,
) -> None:
    """Build complete GitHub Pages /docs output bundle (live images + all 2027 preview months)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    months_dir = out_dir / "months"
    months_dir.mkdir(parents=True, exist_ok=True)

    now_macau = dt.datetime.now(MACAU_TZ)
    updated_str = now_macau.strftime("%Y-%m-%d %H:%M")

    # 1. Live current / prev / next images for reTerminal E1001
    specs = [
        ("calendar", 0),
        ("prev", -1),
        ("next", 1),
    ]
    for base_name, offset in specs:
        ty, tm = shift_month(today.year, today.month, offset)
        for mode_name, suffix in (("gray", ".png"), ("1bit", "_1bit.png")):
            im = render_calendar(
                holidays=holidays,
                target_year=ty,
                target_month=tm,
                today=today,
                mode=mode_name,
                temp=temp,
                hum=hum,
                bat=bat,
                fonts=fonts,
                updated_label=today.isoformat(),
            )
            im.save(out_dir / f"{base_name}{suffix}", format="PNG", optimize=True)

    # 2. Pre-rendered monthly gallery (2026-12 + 2027-01..2027-12) for GitHub Pages preview
    preview_months: List[Tuple[int, int]] = [(2026, 12)] + [(2027, m) for m in range(1, 13)]
    if (today.year, today.month) not in preview_months:
        preview_months.insert(0, (today.year, today.month))

    manifest_months = []
    for y, m in preview_months:
        key = f"{y:04d}-{m:02d}"
        # Keep `today` badge on the real current month; for future preview months, keep countdown relative to real today
        show_today = today if (y == today.year and m == today.month) else None
        for mode_name, suffix in (("gray", ".png"), ("1bit", "_1bit.png")):
            im = render_calendar(
                holidays=holidays,
                target_year=y,
                target_month=m,
                today=show_today if show_today else today,
                mode=mode_name,
                temp=temp,
                hum=hum,
                bat=bat,
                fonts=fonts,
                updated_label=today.isoformat(),
            )
            im.save(months_dir / f"{key}{suffix}", format="PNG", optimize=True)

        m_hols = get_month_holidays(holidays, y, m)
        manifest_months.append(
            {
                "key": key,
                "year": y,
                "month": m,
                "label": f"{y}年{m}月",
                "holidayCount": len(m_hols),
                "gray": f"months/{key}.png",
                "mono": f"months/{key}_1bit.png",
            }
        )

    nxt = find_next_public_holiday(holidays, today)
    status = {
        "today": today.isoformat(),
        "currentMonth": f"{today.year:04d}-{today.month:02d}",
        "updatedAtMacau": updated_str,
        "timezone": "Asia/Macau",
        "nextHoliday": (
            {
                "date": nxt[0].isoformat(),
                "name": nxt[1]["name"],
                "daysLeft": nxt[2],
            }
            if nxt
            else None
        ),
        "months": manifest_months,
    }
    with open(out_dir / "status.json", "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render 800x480 Macau E-Ink Calendar PNGs.")
    parser.add_argument(
        "--holidays",
        default=str(Path(__file__).with_name("holidays_macau.json")),
        help="Path to holidays_macau.json",
    )
    parser.add_argument("--date", help="Override reference date (YYYY-MM-DD), default today in Asia/Macau")
    parser.add_argument("--offset", type=int, default=0, help="Month offset from reference date")
    parser.add_argument("--mode", choices=["gray", "1bit"], default="gray", help="Output color mode")
    parser.add_argument("--temp", help="Optional temperature value, e.g. 21.5")
    parser.add_argument("--hum", help="Optional humidity value, e.g. 62")
    parser.add_argument("--bat", help="Optional battery percentage, e.g. 98")
    parser.add_argument("--no-today", action="store_true", help="Disable today badge")
    parser.add_argument("-o", "--output", help="Output PNG file path (single render mode)")
    parser.add_argument("--build-site", help="Output directory to build full GitHub Pages PNG bundle")

    args = parser.parse_args()
    holidays = load_holidays(Path(args.holidays))
    fonts = FontSet()

    if args.date:
        ref_date = dt.date.fromisoformat(args.date)
    else:
        ref_date = dt.datetime.now(MACAU_TZ).date()

    if args.build_site:
        out_dir = Path(args.build_site)
        build_site(
            out_dir=out_dir,
            holidays=holidays,
            today=ref_date,
            fonts=fonts,
            temp=args.temp,
            hum=args.hum,
            bat=args.bat,
        )
        print(f"Built GitHub Pages calendar bundle in {out_dir} (reference date: {ref_date.isoformat()})")
        return

    ty, tm = shift_month(ref_date.year, ref_date.month, args.offset)
    im = render_calendar(
        holidays=holidays,
        target_year=ty,
        target_month=tm,
        today=None if args.no_today else ref_date,
        mode=args.mode,
        temp=args.temp,
        hum=args.hum,
        bat=args.bat,
        fonts=fonts,
        updated_label=ref_date.isoformat(),
    )
    out_path = Path(args.output or "calendar.png")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG", optimize=True)
    print(f"Saved {out_path} ({im.size[0]}x{im.size[1]}, mode={args.mode})")


if __name__ == "__main__":
    main()
