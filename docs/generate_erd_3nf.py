"""
Generate a crow's-foot ERD (SVG + PNG) for the 3NF Minglanilla Market schema.
Uses only the Python standard library for SVG; PNG via optional Pillow.
"""
from __future__ import annotations

import math
import os
import struct
import zlib

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

# Entity: name -> list of (attribute, pk?, fk?)
ENTITIES = {
    "USERS": [
        ("id", True, False),
        ("name", False, False),
        ("username", False, False),
        ("email", False, False),
        ("password", False, False),
        ("role", False, False),
        ("contact", False, False),
        ("address", False, False),
        ("status", False, False),
    ],
    "SECTIONS": [
        ("id", True, False),
        ("name", False, False),
        ("code", False, False),
        ("sort_order", False, False),
    ],
    "BUSINESS_CATEGORIES": [
        ("id", True, False),
        ("name", False, False),
        ("is_active", False, False),
        ("sort_order", False, False),
    ],
    "VIOLATION_TYPES": [
        ("id", True, False),
        ("name", False, False),
        ("default_fine", False, False),
        ("severity", False, False),
    ],
    "VENDORS": [
        ("id", True, False),
        ("user_id (UQ)", False, True),
        ("shop_type", False, False),
        ("id_status", False, False),
        ("status", False, False),
    ],
    "COLLECTORS": [
        ("id", True, False),
        ("user_id (UQ)", False, True),
        ("position", False, False),
        ("status", False, False),
    ],
    "STAFF_ACCOUNT_DOCUMENTS": [
        ("user_id (PK)", True, True),
        ("valid_id_path", False, False),
        ("papers_path", False, False),
        ("submitted_by", False, True),
    ],
    "STALLS": [
        ("id", True, False),
        ("number", False, False),
        ("section_id", False, True),
        ("category_id", False, True),
        ("length", False, False),
        ("width", False, False),
        ("rate", False, False),
        ("status", False, False),
        ("map_x / map_y", False, False),
    ],
    "STALL_PHOTOS": [
        ("id", True, False),
        ("stall_id", False, True),
        ("file_path", False, False),
        ("uploaded_by", False, True),
    ],
    "STALL_STATUS_HISTORY": [
        ("id", True, False),
        ("stall_id", False, True),
        ("old_status", False, False),
        ("new_status", False, False),
        ("vendor_id", False, True),
        ("changed_by", False, True),
    ],
    "STALL_APPLICATIONS": [
        ("id", True, False),
        ("vendor_id", False, True),
        ("preferred_stall_id", False, True),
        ("business_name", False, False),
        ("shop_type", False, False),
        ("status", False, False),
        ("reviewed_by", False, True),
    ],
    "LEASE_CONTRACTS": [
        ("id", True, False),
        ("vendor_id", False, True),
        ("stall_id", False, True),
        ("start_date", False, False),
        ("end_date", False, False),
        ("monthly_rate", False, False),
        ("status", False, False),
        ("created_by", False, True),
    ],
    "LEASE_RENEWAL_REQUESTS": [
        ("id", True, False),
        ("lease_id", False, True),
        ("start_date", False, False),
        ("end_date", False, False),
        ("monthly_rate", False, False),
        ("status", False, False),
        ("reviewed_by", False, True),
    ],
    "BILLS": [
        ("id", True, False),
        ("vendor_id", False, True),
        ("stall_id", False, True),
        ("lease_id", False, True),
        ("bill_type", False, False),
        ("period", False, False),
        ("due_date", False, False),
        ("amount", False, False),
        ("status", False, False),
    ],
    "PAYMENTS": [
        ("id", True, False),
        ("bill_id", False, True),
        ("vendor_id", False, True),
        ("collector_id", False, True),
        ("lease_id", False, True),
        ("amount", False, False),
        ("method", False, False),
        ("status", False, False),
    ],
    "RECEIPTS": [
        ("id", True, False),
        ("payment_id (UQ)", False, True),
        ("receipt_no", False, False),
        ("issued_on", False, False),
        ("voided", False, False),
    ],
    "VENDOR_ADVANCE_CREDITS": [
        ("id", True, False),
        ("payment_id (UQ)", False, True),
        ("vendor_id", False, True),
        ("lease_id", False, True),
        ("through_period", False, False),
        ("amount", False, False),
        ("remaining", False, False),
    ],
    "UTILITY_BILLS": [
        ("id", True, False),
        ("utility_type", False, False),
        ("vendor_id", False, True),
        ("stall_id", False, True),
        ("period", False, False),
        ("prev_reading", False, False),
        ("curr_reading", False, False),
        ("rate", False, False),
        ("status", False, False),
    ],
    "UTILITY_RATES": [
        ("id", True, False),
        ("utility_type", False, False),
        ("rate", False, False),
        ("unit", False, False),
        ("effective_date", False, False),
        ("set_by", False, True),
    ],
    "VIOLATIONS": [
        ("id", True, False),
        ("vendor_id", False, True),
        ("stall_id", False, True),
        ("violation_type_id", False, True),
        ("description", False, False),
        ("fine", False, False),
        ("status", False, False),
        ("recorded_by", False, True),
    ],
    "VENDOR_ID_SUBMISSIONS": [
        ("id", True, False),
        ("vendor_id", False, True),
        ("user_id", False, True),
        ("status", False, False),
        ("reviewed_by", False, True),
    ],
    "VENDOR_REPORTS": [
        ("id", True, False),
        ("vendor_id", False, True),
        ("stall_id", False, True),
        ("title", False, False),
        ("category", False, False),
        ("status", False, False),
    ],
    "MARKET_ISSUE_REPORTS": [
        ("id", True, False),
        ("reporter_user_id", False, True),
        ("reporter_vendor_id", False, True),
        ("target_user_id", False, True),
        ("target_vendor_id", False, True),
        ("stall_id", False, True),
        ("title", False, False),
        ("status", False, False),
    ],
    "MARKET_ISSUE_NOTICES": [
        ("id", True, False),
        ("report_id", False, True),
        ("target_user_id", False, True),
        ("description", False, False),
        ("issued_by", False, True),
    ],
    "DAILY_COLLECTION_REPORTS": [
        ("id", True, False),
        ("report_date", False, False),
        ("collector_id", False, True),
        ("notes", False, False),
        ("status", False, False),
    ],
    "NOTIFICATIONS": [
        ("id", True, False),
        ("user_id", False, True),
        ("type", False, False),
        ("message", False, False),
        ("is_read", False, False),
    ],
    "AUDIT_LOGS": [
        ("id", True, False),
        ("user_id", False, True),
        ("action", False, False),
        ("entity", False, False),
        ("entity_id", False, False),
        ("timestamp", False, False),
    ],
}

# Layout: entity name -> (col, row) on a grid
LAYOUT = {
    "USERS": (0, 1),
    "STAFF_ACCOUNT_DOCUMENTS": (0, 0),
    "NOTIFICATIONS": (0, 2),
    "AUDIT_LOGS": (0, 3),
    "VENDORS": (1, 1),
    "COLLECTORS": (1, 3),
    "VENDOR_ID_SUBMISSIONS": (1, 0),
    "SECTIONS": (2, 0),
    "BUSINESS_CATEGORIES": (3, 0),
    "STALLS": (2, 1),
    "STALL_PHOTOS": (3, 1),
    "STALL_STATUS_HISTORY": (2, 2),
    "STALL_APPLICATIONS": (1, 2),
    "LEASE_CONTRACTS": (3, 2),
    "LEASE_RENEWAL_REQUESTS": (4, 2),
    "BILLS": (4, 1),
    "PAYMENTS": (5, 1),
    "RECEIPTS": (6, 1),
    "VENDOR_ADVANCE_CREDITS": (5, 2),
    "UTILITY_BILLS": (4, 0),
    "UTILITY_RATES": (5, 0),
    "VIOLATION_TYPES": (6, 0),
    "VIOLATIONS": (6, 2),
    "VENDOR_REPORTS": (3, 3),
    "MARKET_ISSUE_REPORTS": (4, 3),
    "MARKET_ISSUE_NOTICES": (5, 3),
    "DAILY_COLLECTION_REPORTS": (2, 3),
}

# Relationships: (parent, child, parent_card, child_card, label)
# Cards: "1", "0..1", "1..*", "0..*"
RELS = [
    ("USERS", "VENDORS", "1", "0..1", "has vendor profile"),
    ("USERS", "COLLECTORS", "1", "0..1", "has collector profile"),
    ("USERS", "STAFF_ACCOUNT_DOCUMENTS", "1", "0..1", "staff papers"),
    ("USERS", "NOTIFICATIONS", "1", "0..*", "receives"),
    ("USERS", "AUDIT_LOGS", "1", "0..*", "performs"),
    ("SECTIONS", "STALLS", "1", "1..*", "contains"),
    ("BUSINESS_CATEGORIES", "STALLS", "1", "0..*", "classifies"),
    ("STALLS", "STALL_PHOTOS", "1", "0..*", "has photos"),
    ("STALLS", "STALL_STATUS_HISTORY", "1", "0..*", "status log"),
    ("VENDORS", "STALL_APPLICATIONS", "1", "0..*", "applies"),
    ("STALLS", "STALL_APPLICATIONS", "1", "0..*", "preferred stall"),
    ("VENDORS", "LEASE_CONTRACTS", "1", "0..*", "leases"),
    ("STALLS", "LEASE_CONTRACTS", "1", "0..*", "leased as"),
    ("LEASE_CONTRACTS", "LEASE_RENEWAL_REQUESTS", "1", "0..*", "renewal"),
    ("VENDORS", "BILLS", "1", "0..*", "billed"),
    ("LEASE_CONTRACTS", "BILLS", "1", "0..*", "covers"),
    ("STALLS", "BILLS", "1", "0..*", "for stall"),
    ("BILLS", "PAYMENTS", "1", "0..*", "paid by"),
    ("VENDORS", "PAYMENTS", "1", "0..*", "makes"),
    ("COLLECTORS", "PAYMENTS", "1", "0..*", "collects"),
    ("LEASE_CONTRACTS", "PAYMENTS", "1", "0..*", "against lease"),
    ("PAYMENTS", "RECEIPTS", "1", "0..1", "issues"),
    ("PAYMENTS", "VENDOR_ADVANCE_CREDITS", "1", "0..1", "creates credit"),
    ("VENDORS", "VENDOR_ADVANCE_CREDITS", "1", "0..*", "holds"),
    ("LEASE_CONTRACTS", "VENDOR_ADVANCE_CREDITS", "1", "0..*", "applies to"),
    ("VENDORS", "UTILITY_BILLS", "1", "0..*", "utility billed"),
    ("STALLS", "UTILITY_BILLS", "1", "0..*", "metered at"),
    ("USERS", "UTILITY_RATES", "1", "0..*", "sets rate"),
    ("VIOLATION_TYPES", "VIOLATIONS", "1", "0..*", "defines"),
    ("VENDORS", "VIOLATIONS", "1", "0..*", "cited"),
    ("STALLS", "VIOLATIONS", "1", "0..*", "at stall"),
    ("VENDORS", "VENDOR_ID_SUBMISSIONS", "1", "0..*", "submits ID"),
    ("VENDORS", "VENDOR_REPORTS", "1", "0..*", "reports issue"),
    ("STALLS", "VENDOR_REPORTS", "1", "0..*", "about stall"),
    ("USERS", "MARKET_ISSUE_REPORTS", "1", "0..*", "reports"),
    ("MARKET_ISSUE_REPORTS", "MARKET_ISSUE_NOTICES", "1", "0..*", "produces notice"),
    ("COLLECTORS", "DAILY_COLLECTION_REPORTS", "1", "0..*", "submits daily"),
]

COL_W = 260
ROW_H = 290
BOX_W = 220
HEADER_H = 28
ROW_ATTR_H = 16
PAD_X = 40
PAD_Y = 70
TITLE_H = 56


def box_height(name: str) -> int:
    return HEADER_H + len(ENTITIES[name]) * ROW_ATTR_H + 8


def box_origin(name: str) -> tuple[float, float]:
    c, r = LAYOUT[name]
    return PAD_X + c * COL_W, TITLE_H + PAD_Y + r * ROW_H


def box_center(name: str) -> tuple[float, float]:
    x, y = box_origin(name)
    return x + BOX_W / 2, y + box_height(name) / 2


def box_side_point(name: str, toward: tuple[float, float]) -> tuple[float, float]:
    x, y = box_origin(name)
    w, h = BOX_W, box_height(name)
    cx, cy = x + w / 2, y + h / 2
    tx, ty = toward
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    # intersect with rectangle
    scale_x = (w / 2) / abs(dx) if dx else float("inf")
    scale_y = (h / 2) / abs(dy) if dy else float("inf")
    scale = min(scale_x, scale_y)
    return cx + dx * scale, cy + dy * scale


def esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def crow_foot_marker(card: str, x: float, y: float, angle: float, side: str) -> str:
    """Draw crow's foot cardinality at endpoint. angle points along the line toward the entity."""
    # Unit vector into the entity (from line toward box)
    ux, uy = math.cos(angle), math.sin(angle)
    # Perpendicular
    px, py = -uy, ux
    parts = []
    # Foot: three lines meeting at point just outside box, spreading back along -u
    tip_x, tip_y = x, y
    base = 14
    spread = 8
    bx, by = tip_x - ux * base, tip_y - uy * base
    if card in ("1..*", "0..*"):
        # crow's foot
        parts.append(
            f'<line x1="{tip_x:.1f}" y1="{tip_y:.1f}" x2="{bx + px * spread:.1f}" y2="{by + py * spread:.1f}" stroke="#1a1a1a" stroke-width="1.6"/>'
        )
        parts.append(
            f'<line x1="{tip_x:.1f}" y1="{tip_y:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="#1a1a1a" stroke-width="1.6"/>'
        )
        parts.append(
            f'<line x1="{tip_x:.1f}" y1="{tip_y:.1f}" x2="{bx - px * spread:.1f}" y2="{by - py * spread:.1f}" stroke="#1a1a1a" stroke-width="1.6"/>'
        )
        bar_at = 16
    else:
        bar_at = 6

    # Mandatory bar (1 or 1..*)
    if card.startswith("1"):
        bx1 = tip_x - ux * bar_at + px * 7
        by1 = tip_y - uy * bar_at + py * 7
        bx2 = tip_x - ux * bar_at - px * 7
        by2 = tip_y - uy * bar_at - py * 7
        parts.append(
            f'<line x1="{bx1:.1f}" y1="{by1:.1f}" x2="{bx2:.1f}" y2="{by2:.1f}" stroke="#1a1a1a" stroke-width="1.8"/>'
        )
    # Optional circle (0..)
    if card.startswith("0"):
        cx = tip_x - ux * (bar_at + 5)
        cy = tip_y - uy * (bar_at + 5)
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.5" fill="white" stroke="#1a1a1a" stroke-width="1.6"/>'
        )
    return "\n".join(parts)


def draw_entity(name: str) -> str:
    x, y = box_origin(name)
    h = box_height(name)
    attrs = ENTITIES[name]
    lines = [
        f'<g id="ent-{name}">',
        f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{h}" rx="4" ry="4" fill="#fffef8" stroke="#1f3a5f" stroke-width="1.8"/>',
        f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{HEADER_H}" rx="4" ry="4" fill="#1f3a5f"/>',
        f'<rect x="{x}" y="{y + HEADER_H - 4}" width="{BOX_W}" height="4" fill="#1f3a5f"/>',
        f'<text x="{x + BOX_W / 2}" y="{y + 19}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="700" fill="#ffffff">{esc(name)}</text>',
    ]
    for i, (attr, is_pk, is_fk) in enumerate(attrs):
        ay = y + HEADER_H + 12 + i * ROW_ATTR_H
        prefix = ""
        style = ""
        if is_pk:
            prefix = "PK "
            style = ' font-weight="700" text-decoration="underline"'
        elif is_fk:
            prefix = "FK "
            style = ' fill="#0b5cab"'
        else:
            style = ' fill="#222"'
        lines.append(
            f'<text x="{x + 10}" y="{ay}" font-family="Consolas, Menlo, monospace" font-size="11"{style}>{esc(prefix + attr)}</text>'
        )
    lines.append("</g>")
    return "\n".join(lines)


def draw_rel(parent: str, child: str, p_card: str, c_card: str, label: str) -> str:
    pc = box_center(parent)
    cc = box_center(child)
    p_pt = box_side_point(parent, cc)
    c_pt = box_side_point(child, pc)
    # angles: direction of line into each entity
    p_ang = math.atan2(pc[1] - p_pt[1], pc[0] - p_pt[0])
    c_ang = math.atan2(cc[1] - c_pt[1], cc[0] - c_pt[0])
    # shorten line so markers don't sit under the stroke end awkwardly
    mx, my = (p_pt[0] + c_pt[0]) / 2, (p_pt[1] + c_pt[1]) / 2
    parts = [
        f'<line x1="{p_pt[0]:.1f}" y1="{p_pt[1]:.1f}" x2="{c_pt[0]:.1f}" y2="{c_pt[1]:.1f}" stroke="#555" stroke-width="1.2"/>',
        crow_foot_marker(p_card, p_pt[0], p_pt[1], p_ang, "parent"),
        crow_foot_marker(c_card, c_pt[0], c_pt[1], c_ang, "child"),
        f'<text x="{mx:.1f}" y="{my - 4:.1f}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9" fill="#444">{esc(label)}</text>',
    ]
    return "\n".join(parts)


def legend(x: float, y: float) -> str:
    return f"""
<g id="legend">
  <rect x="{x}" y="{y}" width="320" height="118" rx="6" fill="#ffffff" stroke="#1f3a5f" stroke-width="1.4"/>
  <text x="{x + 12}" y="{y + 20}" font-family="Segoe UI, Arial, sans-serif" font-size="13" font-weight="700" fill="#1f3a5f">Crow's foot legend</text>
  <line x1="{x + 20}" y1="{y + 42}" x2="{x + 70}" y2="{y + 42}" stroke="#1a1a1a" stroke-width="1.4"/>
  <line x1="{x + 70}" y1="{y + 42}" x2="{x + 58}" y2="{y + 34}" stroke="#1a1a1a" stroke-width="1.4"/>
  <line x1="{x + 70}" y1="{y + 42}" x2="{x + 58}" y2="{y + 42}" stroke="#1a1a1a" stroke-width="1.4"/>
  <line x1="{x + 70}" y1="{y + 42}" x2="{x + 58}" y2="{y + 50}" stroke="#1a1a1a" stroke-width="1.4"/>
  <text x="{x + 82}" y="{y + 46}" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#222">many (*)</text>
  <line x1="{x + 160}" y1="{y + 34}" x2="{x + 160}" y2="{y + 50}" stroke="#1a1a1a" stroke-width="1.8"/>
  <text x="{x + 172}" y="{y + 46}" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#222">one (1) — bar</text>
  <circle cx="{x + 30}" cy="{y + 72}" r="4.5" fill="white" stroke="#1a1a1a" stroke-width="1.6"/>
  <text x="{x + 42}" y="{y + 76}" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#222">optional (0)</text>
  <text x="{x + 12}" y="{y + 100}" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#222">PK = primary key · FK = foreign key · UQ = unique</text>
</g>
"""


def canvas_size() -> tuple[int, int]:
    max_r = max(r for _, r in LAYOUT.values())
    max_c = max(c for c, _ in LAYOUT.values())
    # account for tallest box in last row
    w = PAD_X * 2 + (max_c + 1) * COL_W + 40
    h = TITLE_H + PAD_Y + (max_r + 1) * ROW_H + 40
    return int(w), int(h)


def build_svg() -> str:
    w, h = canvas_size()
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="100%" height="100%" fill="#f3f6f9"/>',
        f'<text x="{w / 2}" y="28" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="700" fill="#1f3a5f">Minglanilla Public Market — 3NF Entity Relationship Diagram</text>',
        f'<text x="{w / 2}" y="48" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#456">Crow\'s foot notation · Third Normal Form</text>',
        '<g id="relationships">',
    ]
    for rel in RELS:
        parts.append(draw_rel(*rel))
    parts.append("</g>")
    parts.append('<g id="entities">')
    # draw in layout order for readability
    for name in sorted(LAYOUT.keys(), key=lambda n: (LAYOUT[n][1], LAYOUT[n][0])):
        parts.append(draw_entity(name))
    parts.append("</g>")
    parts.append(legend(PAD_X, h - 140))
    parts.append("</svg>")
    return "\n".join(parts)


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    candidates = []
    if bold:
        candidates += [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\consolab.ttf",
        ]
    candidates += [
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _draw_crow_pillow(draw, card: str, x: float, y: float, angle: float) -> None:
    ux, uy = math.cos(angle), math.sin(angle)
    px, py = -uy, ux
    tip_x, tip_y = x, y
    base, spread = 14, 8
    bx, by = tip_x - ux * base, tip_y - uy * base
    ink = (26, 26, 26)
    if card in ("1..*", "0..*"):
        draw.line([(tip_x, tip_y), (bx + px * spread, by + py * spread)], fill=ink, width=2)
        draw.line([(tip_x, tip_y), (bx, by)], fill=ink, width=2)
        draw.line([(tip_x, tip_y), (bx - px * spread, by - py * spread)], fill=ink, width=2)
        bar_at = 16
    else:
        bar_at = 6
    if card.startswith("1"):
        draw.line(
            [
                (tip_x - ux * bar_at + px * 7, tip_y - uy * bar_at + py * 7),
                (tip_x - ux * bar_at - px * 7, tip_y - uy * bar_at - py * 7),
            ],
            fill=ink,
            width=2,
        )
    if card.startswith("0"):
        cx = tip_x - ux * (bar_at + 5)
        cy = tip_y - uy * (bar_at + 5)
        draw.ellipse([cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5], outline=ink, width=2)


def build_png(png_path: str) -> None:
    from PIL import Image, ImageDraw

    w, h = canvas_size()
    img = Image.new("RGB", (w, h), (243, 246, 249))
    draw = ImageDraw.Draw(img)
    title_font = _font(22, bold=True)
    sub_font = _font(12)
    head_font = _font(12, bold=True)
    attr_font = _font(11)
    label_font = _font(9)
    legend_font = _font(11)

    draw.text((w / 2, 10), "Minglanilla Public Market — 3NF Entity Relationship Diagram",
              fill=(31, 58, 95), font=title_font, anchor="mt")
    draw.text((w / 2, 38), "Crow's foot notation · Third Normal Form",
              fill=(69, 102, 102), font=sub_font, anchor="mt")

    # Relationships under entities
    for parent, child, p_card, c_card, label in RELS:
        pc = box_center(parent)
        cc = box_center(child)
        p_pt = box_side_point(parent, cc)
        c_pt = box_side_point(child, pc)
        draw.line([p_pt, c_pt], fill=(85, 85, 85), width=1)
        p_ang = math.atan2(pc[1] - p_pt[1], pc[0] - p_pt[0])
        c_ang = math.atan2(cc[1] - c_pt[1], cc[0] - c_pt[0])
        _draw_crow_pillow(draw, p_card, p_pt[0], p_pt[1], p_ang)
        _draw_crow_pillow(draw, c_card, c_pt[0], c_pt[1], c_ang)
        mx, my = (p_pt[0] + c_pt[0]) / 2, (p_pt[1] + c_pt[1]) / 2
        draw.text((mx, my - 4), label, fill=(68, 68, 68), font=label_font, anchor="mb")

    for name in sorted(LAYOUT.keys(), key=lambda n: (LAYOUT[n][1], LAYOUT[n][0])):
        x, y = box_origin(name)
        bh = box_height(name)
        draw.rounded_rectangle([x, y, x + BOX_W, y + bh], radius=4, fill=(255, 254, 248), outline=(31, 58, 95), width=2)
        draw.rectangle([x, y, x + BOX_W, y + HEADER_H], fill=(31, 58, 95))
        draw.text((x + BOX_W / 2, y + HEADER_H / 2), name, fill=(255, 255, 255), font=head_font, anchor="mm")
        for i, (attr, is_pk, is_fk) in enumerate(ENTITIES[name]):
            ay = y + HEADER_H + 4 + i * ROW_ATTR_H
            prefix = "PK " if is_pk else ("FK " if is_fk else "")
            color = (0, 0, 0) if is_pk else ((11, 92, 171) if is_fk else (34, 34, 34))
            draw.text((x + 10, ay), prefix + attr, fill=color, font=attr_font)

    # Legend
    lx, ly = PAD_X, h - 140
    draw.rounded_rectangle([lx, ly, lx + 320, ly + 118], radius=6, fill=(255, 255, 255), outline=(31, 58, 95), width=2)
    draw.text((lx + 12, ly + 10), "Crow's foot legend", fill=(31, 58, 95), font=head_font)
    draw.line([(lx + 20, ly + 42), (lx + 70, ly + 42)], fill=(26, 26, 26), width=2)
    draw.line([(lx + 70, ly + 42), (lx + 58, ly + 34)], fill=(26, 26, 26), width=2)
    draw.line([(lx + 70, ly + 42), (lx + 58, ly + 42)], fill=(26, 26, 26), width=2)
    draw.line([(lx + 70, ly + 42), (lx + 58, ly + 50)], fill=(26, 26, 26), width=2)
    draw.text((lx + 82, ly + 36), "many (*)", fill=(34, 34, 34), font=legend_font)
    draw.line([(lx + 160, ly + 34), (lx + 160, ly + 50)], fill=(26, 26, 26), width=2)
    draw.text((lx + 172, ly + 36), "one (1) — bar", fill=(34, 34, 34), font=legend_font)
    draw.ellipse([lx + 25, ly + 66, lx + 35, ly + 76], outline=(26, 26, 26), width=2)
    draw.text((lx + 42, ly + 66), "optional (0)", fill=(34, 34, 34), font=legend_font)
    draw.text((lx + 12, ly + 94), "PK = primary key · FK = foreign key · UQ = unique",
              fill=(34, 34, 34), font=legend_font)

    img.save(png_path, "PNG")


def main() -> None:
    svg = build_svg()
    svg_path = os.path.join(OUT_DIR, "erd_3nf_crowsfoot.svg")
    png_path = os.path.join(OUT_DIR, "erd_3nf_crowsfoot.png")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Wrote {svg_path}")
    build_png(png_path)
    print(f"Wrote {png_path}")


if __name__ == "__main__":
    main()

