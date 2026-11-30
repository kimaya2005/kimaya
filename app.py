import sqlite3
import json
import html as py_html
import streamlit as st
import pandas as pd
from barcode import Code128
from barcode.writer import ImageWriter
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
import base64
from streamlit.components.v1 import html

# ---------------------------------------------------------
# DATABASE SETUP (Using Permanent DB Name so data NEVER gets deleted)
# ---------------------------------------------------------
DB_NAME = "raut_enterprise_permanent.db"


def _ensure_vendor_columns(c):
    c.execute("PRAGMA table_info(vendor_barcodes)")
    existing_cols = {col[1] for col in c.fetchall()}
    migrations = {
        "hsn_code": "TEXT DEFAULT ''",
        "quantity_text": "TEXT DEFAULT ''",
        "company_name": "TEXT DEFAULT ''",
    }
    for col_name, col_def in migrations.items():
        if col_name not in existing_cols:
            c.execute(f"ALTER TABLE vendor_barcodes ADD COLUMN {col_name} {col_def}")


def _ensure_custom_sheet_columns(c, default_page_id=1):
    c.execute("PRAGMA table_info(custom_pages)")
    page_cols = {col[1] for col in c.fetchall()}
    if "extra_columns_json" not in page_cols:
        c.execute("ALTER TABLE custom_pages ADD COLUMN extra_columns_json TEXT DEFAULT '[]'")
        c.execute(
            "UPDATE custom_pages SET extra_columns_json = '[]' WHERE extra_columns_json IS NULL OR TRIM(extra_columns_json) = ''"
        )

    c.execute("PRAGMA table_info(custom_sheet_rows)")
    row_cols = {col[1] for col in c.fetchall()}
    if "page_id" not in row_cols:
        c.execute(
            f"ALTER TABLE custom_sheet_rows ADD COLUMN page_id INTEGER NOT NULL DEFAULT {int(default_page_id)}"
        )
        c.execute(
            "UPDATE custom_sheet_rows SET page_id = ? WHERE page_id IS NULL OR page_id = 0",
            (int(default_page_id),),
        )
    if "extra_data_json" not in row_cols:
        c.execute("ALTER TABLE custom_sheet_rows ADD COLUMN extra_data_json TEXT DEFAULT '{}'")
        c.execute(
            "UPDATE custom_sheet_rows SET extra_data_json = '{}' WHERE extra_data_json IS NULL OR TRIM(extra_data_json) = ''"
        )


def init_db():
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys = ON")
    c = conn.cursor()

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            force_logout INTEGER DEFAULT 0
        )
    """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_name TEXT UNIQUE NOT NULL,
            barcode_id TEXT UNIQUE NOT NULL,
            price TEXT DEFAULT '',
            slot_category TEXT DEFAULT ''
        )
    """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_barcodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            barcode_no TEXT NOT NULL,
            sku_code TEXT DEFAULT '',
            batch_code TEXT DEFAULT '',
            net_qty TEXT DEFAULT '',
            mrp_text TEXT DEFAULT '',
            serial_code TEXT DEFAULT '',
            hsn_code TEXT DEFAULT '',
            quantity_text TEXT DEFAULT '',
            company_name TEXT DEFAULT '',
            created_by TEXT DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """
    )
    _ensure_vendor_columns(c)

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS trash_bin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_id INTEGER,
            item_name TEXT UNIQUE NOT NULL,
            barcode_id TEXT UNIQUE NOT NULL,
            price TEXT DEFAULT '',
            slot_category TEXT DEFAULT '',
            deleted_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS downloaded_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_name TEXT NOT NULL,
            barcode_id TEXT NOT NULL,
            price TEXT DEFAULT '',
            slot_category TEXT DEFAULT '',
            downloaded_by TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            action_type TEXT NOT NULL,
            details TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS custom_pages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            page_name TEXT UNIQUE NOT NULL,
            description_text TEXT DEFAULT '',
            extra_columns_json TEXT DEFAULT '[]',
            updated_by TEXT DEFAULT '',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    c.execute("SELECT id FROM custom_pages ORDER BY id ASC LIMIT 1")
    first_page = c.fetchone()
    if not first_page:
        c.execute(
            "INSERT INTO custom_pages (page_name, description_text, extra_columns_json, updated_by) VALUES (?, ?, ?, ?)",
            ("Page 1 - Main Sheet", "", "[]", "system"),
        )
        conn.commit()
        c.execute("SELECT id FROM custom_pages ORDER BY id ASC LIMIT 1")
        first_page = c.fetchone()
    default_page_id = first_page[0]

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS custom_sheet_rows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            page_id INTEGER NOT NULL DEFAULT 1,
            product TEXT DEFAULT '',
            history_note TEXT DEFAULT '',
            price TEXT DEFAULT '',
            extra_info TEXT DEFAULT '',
            extra_data_json TEXT DEFAULT '{}',
            updated_by TEXT DEFAULT '',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (page_id) REFERENCES custom_pages(id) ON DELETE CASCADE
        )
    """
    )

    _ensure_custom_sheet_columns(c, default_page_id=default_page_id)

    c.execute("SELECT * FROM users WHERE username = ?", ("admin",))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (username, password, role, force_logout) VALUES (?, ?, ?, ?)",
            ("admin", "raut123", "Admin", 0),
        )

    c.execute("SELECT * FROM users WHERE username = ?", ("employee",))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (username, password, role, force_logout) VALUES (?, ?, ?, ?)",
            ("employee", "emp123", "Employee", 0),
        )

    c.execute("SELECT * FROM inventory")
    if not c.fetchone():
        c.execute(
            "INSERT INTO inventory (item_name, barcode_id, price, slot_category) VALUES (?, ?, ?, ?)",
            ("10 no nut - 1/2 inch", "0000000000001", "500/-", "Hardware"),
        )

    conn.commit()
    conn.close()


init_db()


def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys = ON")
    c = conn.cursor()
    _ensure_vendor_columns(c)
    c.execute("SELECT id FROM custom_pages ORDER BY id ASC LIMIT 1")
    fp = c.fetchone()
    def_pid = fp[0] if fp else 1
    _ensure_custom_sheet_columns(c, default_page_id=def_pid)
    conn.commit()
    return conn


def _parse_extra_columns(extra_columns_json):
    """Returns a clean list of unique custom column names for a sheet page."""
    raw = str(extra_columns_json or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            clean_cols = []
            for item in parsed:
                name = str(item or "").strip()
                if name and name not in clean_cols and name not in ("id", "product", "price", "extra_info", "history_note"):
                    clean_cols.append(name)
            return clean_cols
    except Exception:
        pass
    return []


def _parse_extra_row_data(extra_data_json):
    raw = str(extra_data_json or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v or "") for k, v in parsed.items()}
    except Exception:
        pass
    return {}


def _load_sheet_dataframe(conn, page_id, extra_columns):
    """Loads custom sheet rows for a page including any dynamically added columns."""
    raw_rows_df = pd.read_sql_query(
        """
        SELECT id, product, history_note, price, extra_info, extra_data_json
        FROM custom_sheet_rows
        WHERE page_id = ?
        ORDER BY id ASC
        """,
        conn,
        params=(int(page_id),),
    )

    records = []
    for _, r in raw_rows_df.iterrows():
        row_extras = _parse_extra_row_data(r.get("extra_data_json"))
        rec = {
            "id": int(r["id"]),
            "product": str(r.get("product") or ""),
            "price": str(r.get("price") or ""),
            "extra_info": str(r.get("extra_info") or ""),
        }
        for col_name in extra_columns:
            rec[col_name] = str(row_extras.get(col_name) or "")
        rec["history_note"] = str(r.get("history_note") or "")
        records.append(rec)

    base_cols = ["id", "product", "price", "extra_info"] + list(extra_columns) + ["history_note"]
    if not records:
        return pd.DataFrame(columns=base_cols)
    return pd.DataFrame(records)[base_cols]


def log_activity(username, action_type, details):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute(
            "INSERT INTO activity_logs (username, action_type, details) VALUES (?, ?, ?)",
            (username, action_type, details),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def record_download_history(item_name, barcode_id, username):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute(
            "SELECT price, slot_category FROM inventory WHERE barcode_id = ?",
            (barcode_id,),
        )
        res = c.fetchone()
        price = res[0] if res else ""
        slot = res[1] if res else ""

        c.execute(
            "INSERT INTO downloaded_history (item_name, barcode_id, price, slot_category, downloaded_by) VALUES (?, ?, ?, ?, ?)",
            (item_name, barcode_id, price, slot, username),
        )
        conn.commit()
        conn.close()
        log_activity(username, "DOWNLOAD_PRINT_STICKER", f"Downloaded/Printed sticker for {item_name} ({barcode_id}).")
    except Exception:
        pass


def inject_print_css():
    """Hides non-sheet Streamlit UI on print while keeping printable sheet cards visible."""
    st.markdown(
        """
        <style>
        @media print {
            @page {
                size: A4 portrait;
                margin: 10mm;
            }
            [data-testid="stSidebar"],
            [data-testid="stHeader"],
            [data-testid="stToolbar"],
            [data-testid="stDecoration"],
            [data-testid="stStatusWidget"],
            [data-testid="stAppViewBlockSpacer"],
            [data-testid="stHeading"],
            h1, h2, h3, h4, h5, h6,
            hr,
            .stMarkdown,
            .stAlert,
            .stButton,
            .stDownloadButton,
            .stTextInput,
            .stTextArea,
            .stNumberInput,
            .stSelectbox,
            .stRadio,
            .stTabs,
            [data-testid="stDataFrame"],
            [data-testid="stExpander"] {
                display: none !important;
            }
            [data-testid="stMain"],
            [data-testid="stMainBlockContainer"],
            .main,
            .main .block-container,
            [data-testid="stVerticalBlock"],
            .element-container,
            .stHtml {
                width: 100% !important;
                max-width: 100% !important;
                margin: 0 !important;
                padding: 0 !important;
                border: none !important;
                box-shadow: none !important;
                background: #ffffff !important;
            }
            iframe {
                display: block !important;
                width: 100% !important;
                border: none !important;
                margin: 0 !important;
                padding: 0 !important;
                background: #ffffff !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _extract_live_editor_df(page_id, db_df):
    """Merges any unsaved edits from Streamlit data_editor session state safely."""
    editor_key = f"manual_excel_table_{page_id}"
    state_val = st.session_state.get(editor_key)
    if not isinstance(state_val, dict):
        return db_df.copy()

    df_out = db_df.copy().reset_index(drop=True)
    edited_rows = state_val.get("edited_rows") or {}
    for row_idx_str, changes in edited_rows.items():
        try:
            r_idx = int(row_idx_str)
            if 0 <= r_idx < len(df_out) and isinstance(changes, dict):
                for col_name, new_val in changes.items():
                    if col_name in df_out.columns:
                        df_out.at[r_idx, col_name] = new_val
        except (ValueError, TypeError):
            continue

    deleted_rows = state_val.get("deleted_rows") or []
    valid_del = []
    for d_idx in deleted_rows:
        try:
            idx_int = int(d_idx)
            if 0 <= idx_int < len(df_out):
                valid_del.append(idx_int)
        except (ValueError, TypeError):
            continue
    if valid_del:
        df_out = df_out.drop(index=valid_del).reset_index(drop=True)

    added_rows = state_val.get("added_rows") or []
    for offset, add_dict in enumerate(added_rows):
        if isinstance(add_dict, dict):
            next_id = (
                int(df_out["id"].max()) + 1 + offset
                if (not df_out.empty and "id" in df_out.columns and df_out["id"].notna().any())
                else (len(df_out) + 1 + offset)
            )
            new_row = {col: "" for col in df_out.columns}
            new_row["id"] = next_id
            for k, v in add_dict.items():
                if k in new_row:
                    new_row[k] = v
            df_out = pd.concat([df_out, pd.DataFrame([new_row])], ignore_index=True)

    return df_out


def _parse_lower_rows_from_desc(description_text):
    """Parses optional lower table rows stored in description_text without forcing any heading."""
    raw = str(description_text or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("lower_rows"), list):
            return parsed["lower_rows"]
        if isinstance(parsed, list):
            return parsed
    except Exception:
        pass
    rows = []
    for line in raw.splitlines():
        clean_l = line.strip()
        if clean_l:
            rows.append({"col_a": clean_l, "col_b": ""})
    return rows


def build_custom_sheet_print_html(
    page_title,
    df,
    description_text,
    custom_heading="",
    blank_rows_count=12,
    lower_rows_count=6,
    auto_print=False,
):
    """
    Builds a clean printable sheet with:
      - Centered header: RAUT ENTERPRISES
      - Second line: Vehicle No. line + spaced larger blank checkbox in middle + Date field
      - Optional user-defined heading (if typed)
      - Table 1 with numbered rows (1..N) plus 1 extra bottom row where 'Labour Work'
        prints in the Description column.
    """
    heading_txt = str(custom_heading if custom_heading is not None else "").strip()
    heading_html = (
        f'<div class="sheet-heading">{py_html.escape(heading_txt)}</div>'
        if heading_txt
        else ""
    )

    extra_cols = []
    if df is not None and not df.empty:
        for col in df.columns:
            if col not in ("id", "product", "price", "history_note", "extra_info"):
                extra_cols.append(col)

    extra_th_html = "".join(
        f'<th class="col-extra">{py_html.escape(str(c))}</th>' for c in extra_cols
    )
    total_upper_cols = 3 + len(extra_cols)
    big_colspan = max(1, total_upper_cols - 1)

    filled_rows = []
    sr_counter = 1
    if df is not None and not df.empty:
        for _, r in df.iterrows():
            desc_val = str(r.get("product") or "").strip()
            qty_val = str(r.get("price") or "").strip()
            ex_cells = []
            has_ex = False
            for c in extra_cols:
                val = str(r.get(c) or "").strip()
                if val:
                    has_ex = True
                ex_cells.append(f'<td class="col-extra">{py_html.escape(val)}</td>')

            if any([desc_val, qty_val, has_ex]):
                filled_rows.append(
                    f"""
                    <tr>
                        <td class="col-sr">{sr_counter}</td>
                        <td class="col-desc">{py_html.escape(desc_val)}</td>
                        <td class="col-qty">{py_html.escape(qty_val)}</td>
                        {"".join(ex_cells)}
                    </tr>
                    """
                )
                sr_counter += 1

    target_min_rows = max(int(blank_rows_count or 0), len(filled_rows) + 4)
    blank_needed = max(0, target_min_rows - len(filled_rows))
    blank_ex_cells = "".join('<td class="col-extra">&nbsp;</td>' for _ in extra_cols)
    for _ in range(blank_needed):
        filled_rows.append(
            f"""
            <tr class="pen-row">
                <td class="col-sr">{sr_counter}</td>
                <td class="col-desc">&nbsp;</td>
                <td class="col-qty">&nbsp;</td>
                {blank_ex_cells}
            </tr>
            """
        )
        sr_counter += 1

    # 1 extra row at the bottom of Table 1 with 'Labour Work' in the Description column
    labour_work_row_html = f"""
            <tr class="labour-work-row">
                <td class="col-sr">{sr_counter}</td>
                <td class="col-desc col-labour-label">Labour Work</td>
                <td class="col-qty">&nbsp;</td>
                {blank_ex_cells}
            </tr>
    """

    lower_rows_num = max(5, min(6, int(lower_rows_count or 6)))
    lower_items = _parse_lower_rows_from_desc(description_text)
    lower_tr_html = []
    for idx_r in range(lower_rows_num):
        item_r = lower_items[idx_r] if idx_r < len(lower_items) and isinstance(lower_items[idx_r], dict) else {}
        big_txt = py_html.escape(str(item_r.get("col_a") or "").strip()) or "&nbsp;"
        small_txt = py_html.escape(str(item_r.get("col_b") or "").strip()) or "&nbsp;"
        lower_tr_html.append(
            f"""
            <tr class="lower-row">
                <td colspan="{big_colspan}" class="col-big">{big_txt}</td>
                <td class="col-small">{small_txt}</td>
            </tr>
            """
        )

    gap_row_html = f'<tr class="table-split-gap"><td colspan="{total_upper_cols}"></td></tr>'

    print_script = (
        """
        <script>
            window.onload = function() {
                setTimeout(function() {
                    window.focus();
                    window.print();
                }, 250);
            };
        </script>
        """
        if auto_print
        else ""
    )

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8" />
    <title>Print Sheet</title>
    <style>
        @page {{
            size: A4 portrait;
            margin: 12mm;
        }}
        * {{
            box-sizing: border-box;
        }}
        body {{
            font-family: 'Segoe UI', Arial, sans-serif;
            color: #0f172a;
            background: #ffffff;
            margin: 0;
            padding: 12px;
        }}
        .no-print-bar {{
            margin-bottom: 10px;
            text-align: right;
        }}
        .btn-print-now {{
            background: #16a34a;
            color: #ffffff;
            border: none;
            border-radius: 6px;
            padding: 7px 14px;
            font-size: 12px;
            font-weight: 700;
            cursor: pointer;
        }}
        .company-brand-center {{
            text-align: center;
            font-size: 22px;
            font-weight: 800;
            letter-spacing: 0.6px;
            color: #0f172a;
            text-transform: uppercase;
            margin-bottom: 8px;
        }}
        .sub-meta-line {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 24px;
            border-bottom: 2px solid #334155;
            padding-bottom: 8px;
            margin-bottom: 12px;
            font-size: 13px;
            font-weight: 700;
            color: #0f172a;
        }}
        .meta-left-group {{
            display: inline-flex;
            align-items: flex-end;
            white-space: nowrap;
        }}
        .meta-field {{
            display: inline-flex;
            align-items: flex-end;
            white-space: nowrap;
        }}
        .vhno-line {{
            display: inline-block;
            width: 220px;
            border-bottom: 1.5px solid #334155;
            margin-left: 6px;
        }}
        .vhno-checkbox {{
            display: inline-block;
            width: 20px;
            height: 20px;
            border: 1.8px solid #334155;
            margin-left: 34px;
            margin-right: 34px;
            background: #ffffff;
            flex-shrink: 0;
        }}
        .date-line {{
            display: inline-block;
            width: 120px;
            border-bottom: 1.5px solid #334155;
            margin-left: 6px;
        }}
        .sheet-heading {{
            font-size: 16px;
            font-weight: 700;
            color: #0f172a;
            margin-bottom: 12px;
        }}
        table.unified-sheet-table {{
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 0;
            table-layout: fixed;
        }}
        table.unified-sheet-table th,
        table.unified-sheet-table td {{
            border: 1px solid #475569;
            padding: 8px 10px;
            text-align: left;
            vertical-align: middle;
            word-break: break-word;
            font-size: 12px;
        }}
        table.unified-sheet-table th {{
            background: #f8fafc;
            font-weight: 700;
            height: 34px;
        }}
        .col-sr {{
            width: 14%;
            text-align: center;
            font-weight: 600;
        }}
        .col-labour-label {{
            font-weight: 700;
            color: #0f172a;
            background: #f8fafc;
        }}
        .col-desc {{
            width: 68%;
        }}
        .col-qty {{
            width: 18%;
            text-align: center;
        }}
        .col-extra {{
            text-align: left;
        }}
        tr.pen-row td,
        tr.labour-work-row td {{
            height: 34px;
            background: #ffffff;
        }}
        tr.labour-work-row td.col-labour-label {{
            background: #f8fafc;
        }}
        tr.table-split-gap td {{
            height: 14px;
            padding: 0;
            border-left: none !important;
            border-right: none !important;
            background: #ffffff;
        }}
        tr.lower-row td {{
            height: 34px;
            background: #ffffff;
        }}
        @media print {{
            body {{
                padding: 0;
            }}
            .no-print-bar {{
                display: none !important;
            }}
        }}
    </style>
</head>
<body>
    <div class="no-print-bar">
        <button type="button" class="btn-print-now" onclick="window.print()">🖨️ Print / Xerox Now</button>
    </div>
    <div class="company-brand-center">Raut Enterprises</div>
    <div class="sub-meta-line">
        <div class="meta-left-group">
            <span class="meta-field">Vehicle No.: <span class="vhno-line">&nbsp;</span></span>
            <span class="vhno-checkbox"></span>
        </div>
        <div class="meta-field">Date: <span class="date-line">&nbsp;</span></div>
    </div>
    {heading_html}
    <table class="unified-sheet-table">
        <thead>
            <tr>
                <th class="col-sr">Sr. No.</th>
                <th class="col-desc">Description</th>
                <th class="col-qty">Quantity</th>
                {extra_th_html}
            </tr>
        </thead>
        <tbody>
            {"".join(filled_rows)}
            {labour_work_row_html}
            {gap_row_html}
            {"".join(lower_tr_html)}
        </tbody>
    </table>
    {print_script}
</body>
</html>"""


def render_inline_custom_sheet_print_panel(
    page_title,
    df,
    description_text,
    custom_heading="",
    blank_rows_count=12,
    lower_rows_count=6,
):
    """Renders an inline printable sheet card directly on the page."""
    doc_html = build_custom_sheet_print_html(
        page_title=page_title,
        df=df,
        description_text=description_text,
        custom_heading=custom_heading,
        blank_rows_count=blank_rows_count,
        lower_rows_count=lower_rows_count,
        auto_print=False,
    )
    row_count = max(int(blank_rows_count or 0), len(df) if df is not None else 0, 6) + int(lower_rows_count or 6) + 1
    frame_h = min(1350, max(450, row_count * 36 + 260))
    html(doc_html, height=frame_h, scrolling=True)


def _load_font(size_px, bold=True):
    font_paths = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            "DejaVuSans-Bold.ttf",
            "arialbd.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
            "DejaVuSans.ttf",
            "arial.ttf",
        ]
    )
    for path in font_paths:
        try:
            return ImageFont.truetype(path, size_px)
        except IOError:
            continue
    try:
        return ImageFont.load_default(size=size_px)
    except TypeError:
        return ImageFont.load_default()


def _draw_fitted_text(draw, text, x, y, max_w, font_size_px, bold=True, fill="#000000", align="left"):
    """Draws fitted text inside max_w and returns (drawn_w, drawn_h)."""
    txt = str(text or "").strip()
    if not txt or max_w <= 6:
        return 0, 0
    curr_size = font_size_px
    font = _load_font(curr_size, bold=bold)
    bbox = draw.textbbox((0, 0), txt, font=font)
    while (bbox[2] - bbox[0]) > max_w and curr_size > 14:
        curr_size -= 2
        font = _load_font(curr_size, bold=bold)
        bbox = draw.textbbox((0, 0), txt, font=font)
    truncated = False
    while (bbox[2] - bbox[0]) > max_w and len(txt) > 2:
        txt = txt[:-1]
        truncated = True
        bbox = draw.textbbox((0, 0), txt + "…", font=font)
    if truncated:
        txt = txt + "…"
        bbox = draw.textbbox((0, 0), txt, font=font)
    dw = bbox[2] - bbox[0]
    dh = bbox[3] - bbox[1]
    draw_x = (x + max_w - dw) if align == "right" else x
    draw.text((draw_x, y), txt, fill=fill, font=font)
    return dw, dh


def _format_price_slash(price_text):
    """Formats price string as e.g. '500/-' or '₹500/-'."""
    p = str(price_text or "").strip()
    if not p:
        return ""
    if p.endswith("/-"):
        return p
    if p.endswith("/"):
        return p + "-"
    return f"{p}/-"


def _render_scannable_bars_only(barcode_text, scale=4, height_mm=14.0, width_mm=0.36):
    """Generates clean, high-contrast Code128 bars without overlapping text."""
    writer_options = {
        "module_width": width_mm * scale,
        "module_height": height_mm * scale,
        "quiet_zone": 4 * scale,
        "write_text": False,
    }
    rv = BytesIO()
    Code128(str(barcode_text), writer=ImageWriter()).write(rv, options=writer_options)
    rv.seek(0)
    return Image.open(rv).convert("RGB")


# Helper function: Clean professional sticker sized for 63.5mm x 33.9mm (24 stickers per A4 sheet, 3x8)
def generate_custom_barcode_image(item_name, barcode_text, price_text=""):
    scale = 4
    target_w = 635 * scale
    target_h = 339 * scale
    sticker_img = Image.new("RGB", (target_w, target_h), "white")
    draw = ImageDraw.Draw(sticker_img)

    pad_x = 18 * scale
    usable_w = target_w - (pad_x * 2)

    name_str = str(item_name or "").strip().upper()
    price_str = _format_price_slash(price_text)

    font_price = _load_font(24 * scale, bold=True)
    font_code = _load_font(18 * scale, bold=True)

    text_y = 11 * scale
    if price_str:
        p_bbox = draw.textbbox((0, 0), price_str, font=font_price)
        price_w = min(int(usable_w * 0.34), (p_bbox[2] - p_bbox[0]) + 8 * scale)
        name_max_w = max(40 * scale, usable_w - price_w - 10 * scale)

        _draw_fitted_text(
            draw,
            name_str,
            pad_x,
            text_y,
            name_max_w,
            24 * scale,
            bold=True,
            fill="#111111",
            align="left",
        )
        _draw_fitted_text(
            draw,
            price_str,
            target_w - pad_x - price_w,
            text_y,
            price_w,
            24 * scale,
            bold=True,
            fill="#111111",
            align="right",
        )
    else:
        _draw_fitted_text(
            draw,
            name_str,
            pad_x,
            text_y,
            usable_w,
            24 * scale,
            bold=True,
            fill="#111111",
            align="left",
        )

    line_y = 48 * scale
    draw.line([(pad_x, line_y), (target_w - pad_x, line_y)], fill="#222222", width=2 * scale)

    bc_str = str(barcode_text).strip()
    code_bbox = draw.textbbox((0, 0), bc_str, font=font_code)
    code_h = (code_bbox[3] - code_bbox[1]) + 10 * scale

    bars_img = _render_scannable_bars_only(bc_str, scale=scale)
    bw, bh = bars_img.size

    avail_h = max(40 * scale, target_h - (line_y + 12 * scale) - code_h)
    avail_w = target_w - 32 * scale
    ratio = min(avail_w / max(1, bw), avail_h / max(1, bh))
    new_bw = max(1, int(bw * ratio))
    new_bh = max(1, int(bh * ratio))
    resized_bars = bars_img.resize((new_bw, new_bh), Image.Resampling.LANCZOS)

    bc_x = (target_w - new_bw) // 2
    bc_y = line_y + 8 * scale + max(0, (avail_h - new_bh) // 2)
    sticker_img.paste(resized_bars, (bc_x, bc_y))

    code_w = code_bbox[2] - code_bbox[0]
    code_x = max(12 * scale, (target_w - code_w) // 2)
    code_y = min(target_h - code_h + 2 * scale, bc_y + new_bh + 6 * scale)
    draw.text((code_x, code_y), bc_str, fill="#111111", font=font_code)

    final_w = target_w // scale
    final_h = target_h // scale
    sticker_img = sticker_img.resize((final_w, final_h), Image.Resampling.LANCZOS)

    final_io = BytesIO()
    sticker_img.save(final_io, format="PNG")
    final_io.seek(0)
    return final_io


def generate_vendor_custom_sticker(
    barcode_no,
    sku_code="",
    batch_code="",
    net_qty="",
    mrp_text="",
    serial_code="",
    hsn_code="",
    quantity_text="",
    company_name="",
):
    """
    Generates a cleanly spaced label sized for 105mm x 70mm (A4-8 sheet, 2x4):
      - Top: Main scannable barcode
      - Row 1: Bold Quantity/Net (left) + Bold Main Barcode ID
      - Row 2: HSN / Origin / MRP (left) + Bold SKU/Batch/Serial (right)
      - Row 3 (bottom-aligned cleanly with balanced vertical spacing):
        Small scannable barcode + Bold Batch/Serial code (left) + Bold Company Name (right)
    Optional HSN Code, Quantity, and Company Name print in BOLD whenever provided.
    """
    scale = 2
    target_w = 1050 * scale
    target_h = 700 * scale
    img = Image.new("RGB", (target_w, target_h), "white")
    draw = ImageDraw.Draw(img)

    pad_x = 32 * scale
    usable_w = target_w - (pad_x * 2)

    bc_main = str(barcode_no).strip()
    qty_val = str(quantity_text or "").strip()
    net_val = str(net_qty or "").strip()
    hsn_val = str(hsn_code or "").strip()
    comp_val = str(company_name or "").strip()
    sku_val = str(sku_code or "").strip()
    batch_val = str(batch_code or "").strip()
    mrp_val = str(mrp_text or "").strip()
    ser_val = str(serial_code or "").strip()

    y_top = 20 * scale
    top_bar_h = 152 * scale
    main_bars = _render_scannable_bars_only(bc_main, scale=scale, height_mm=15.0, width_mm=0.40)
    mw, mh = main_bars.size
    max_top_w = int(usable_w * 0.72)
    ratio_top = min(max_top_w / max(1, mw), top_bar_h / max(1, mh))
    new_mw = max(1, int(mw * ratio_top))
    new_mh = max(1, int(mh * ratio_top))
    resized_main_bars = main_bars.resize((new_mw, new_mh), Image.Resampling.LANCZOS)
    img.paste(resized_main_bars, (pad_x, y_top))

    y_row1 = y_top + new_mh + 10 * scale
    qty_display = qty_val or net_val
    id_x = pad_x
    row1_h = 56 * scale
    if qty_display:
        qw, qh = _draw_fitted_text(
            draw,
            qty_display,
            pad_x,
            y_row1 + 2 * scale,
            135 * scale,
            48 * scale,
            bold=True,
            fill="#000000",
        )
        id_x = pad_x + max(qw + 26 * scale, 96 * scale)
        row1_h = max(row1_h, qh)

    _, id_h = _draw_fitted_text(
        draw,
        bc_main.upper(),
        id_x,
        y_row1,
        usable_w - (id_x - pad_x),
        54 * scale,
        bold=True,
        fill="#000000",
    )
    row1_h = max(row1_h, id_h)

    bot_code_val = batch_val or ser_val or ""
    bot_area_h = 132 * scale
    y_bot = target_h - bot_area_h - 18 * scale

    y_row2 = y_row1 + row1_h + max(18 * scale, (y_bot - (y_row1 + row1_h) - 42 * scale) // 2)

    left_sec_parts = []
    if hsn_val:
        left_sec_parts.append(hsn_val if "hsn" in hsn_val.lower() else f"HSN {hsn_val}")
    if qty_val and net_val and net_val != qty_val:
        left_sec_parts.append(net_val)
    if mrp_val:
        left_sec_parts.append(mrp_val if "mrp" in mrp_val.lower() else f"MRP Rs.{mrp_val}")

    right_sec_parts = []
    if sku_val:
        right_sec_parts.append(sku_val)
    if batch_val and bot_code_val != batch_val:
        right_sec_parts.append(batch_val)
    if ser_val and bot_code_val != ser_val:
        right_sec_parts.append(ser_val)

    left_sec_str = "   ".join(left_sec_parts)
    right_sec_str = "   ".join(right_sec_parts)

    if right_sec_str:
        _draw_fitted_text(
            draw,
            right_sec_str,
            pad_x,
            y_row2,
            int(usable_w * 0.58),
            34 * scale,
            bold=True,
            fill="#000000",
            align="right",
        )
    if left_sec_str:
        _draw_fitted_text(
            draw,
            left_sec_str,
            pad_x,
            y_row2 + 4 * scale,
            int(usable_w * 0.40),
            24 * scale,
            bold=bool(hsn_val),
            fill="#000000",
            align="left",
        )

    small_bars = _render_scannable_bars_only(
        bc_main,
        scale=scale,
        height_mm=12.0,
        width_mm=0.35,
    )
    sb_w, sb_h = small_bars.size
    max_sb_w = 270 * scale
    ratio_sb = min(max_sb_w / max(1, sb_w), (bot_area_h * 0.88) / max(1, sb_h))
    new_sb_w = max(1, int(sb_w * ratio_sb))
    new_sb_h = max(1, int(sb_h * ratio_sb))
    resized_small_bars = small_bars.resize((new_sb_w, new_sb_h), Image.Resampling.LANCZOS)
    img.paste(resized_small_bars, (pad_x, y_bot + max(0, (bot_area_h - new_sb_h) // 2)))

    code_start_x = pad_x + new_sb_w + 20 * scale
    comp_max_w = int(usable_w * 0.42) if comp_val else 0
    code_avail_w = max(90 * scale, (target_w - pad_x - comp_max_w - 14 * scale) - code_start_x)

    if bot_code_val:
        code_font = _load_font(34 * scale, bold=True)
        cb = draw.textbbox((0, 0), bot_code_val, font=code_font)
        ch = cb[3] - cb[1]
        _draw_fitted_text(
            draw,
            bot_code_val,
            code_start_x,
            y_bot + max(0, (bot_area_h - ch) // 2),
            code_avail_w,
            34 * scale,
            bold=True,
            fill="#000000",
            align="left",
        )

    if comp_val:
        comp_font = _load_font(36 * scale, bold=True)
        cpb = draw.textbbox((0, 0), comp_val.upper(), font=comp_font)
        cph = cpb[3] - cpb[1]
        _draw_fitted_text(
            draw,
            comp_val.upper(),
            target_w - pad_x - comp_max_w,
            y_bot + max(0, (bot_area_h - cph) // 2),
            comp_max_w,
            36 * scale,
            bold=True,
            fill="#000000",
            align="right",
        )

    final_img = img.resize((target_w // scale, target_h // scale), Image.Resampling.LANCZOS)
    out_io = BytesIO()
    final_img.save(out_io, format="PNG")
    out_io.seek(0)
    return out_io


def build_a4_8_grid_html(slots_8, top_offset_mm=8.5, left_offset_mm=0.0, auto_print=False):
    """slots_8: list of 8 dicts {'name','barcode','b64'} or None (2 cols x 4 rows, 105mm x 70mm)."""
    cells_html = []
    for idx in range(8):
        slot = slots_8[idx]
        if slot:
            cells_html.append(
                f"""
                <div class="label-cell active">
                    <img src="data:image/png;base64,{slot['b64']}" />
                </div>
                """
            )
        else:
            cells_html.append('<div class="label-cell blank-cell"></div>')

    grid_body = "\n".join(cells_html)
    print_script = (
        """
        <script>
            window.onload = function() {
                setTimeout(function() {
                    window.print();
                }, 300);
            };
        </script>
        """
        if auto_print
        else ""
    )

    return f"""
    <html>
    <head>
        <meta charset="utf-8" />
        <title>A4 8-Sticker Sheet (105mm x 70mm)</title>
        <style>
            @page {{
                size: A4 portrait;
                margin: 0;
            }}
            * {{
                box-sizing: border-box;
                page-break-inside: avoid;
                break-inside: avoid;
            }}
            html, body {{
                margin: 0;
                padding: 0;
                width: 210mm;
                height: 294mm;
                background: #ffffff;
            }}
            .a4-sheet {{
                width: 210mm;
                height: 280mm;
                margin: {top_offset_mm}mm 0 0 {left_offset_mm}mm;
                border: 1px solid #cbd5e1;
                background: white;
                display: grid;
                grid-template-columns: repeat(2, 105mm);
                grid-template-rows: repeat(4, 70mm);
                page-break-after: avoid;
                break-after: avoid;
            }}
            .label-cell {{
                width: 105mm;
                height: 70mm;
                border: 1px dashed #cbd5e1;
                display: flex;
                justify-content: center;
                align-items: center;
                padding: 1mm;
            }}
            .label-cell.active {{
                border: 1.5px solid #334155;
            }}
            .label-cell img {{
                width: 103mm;
                height: 68mm;
                object-fit: contain;
            }}
        </style>
    </head>
    <body>
        <div class="a4-sheet">
            {grid_body}
        </div>
        {print_script}
    </body>
    </html>
    """


def render_interactive_8_sheet_and_print(sticker_item, enabled_box_indices, top_offset_mm=8.5, left_offset_mm=0.0):
    """
    Renders an interactive 8-box (2x4) A4 sheet (105mm x 70mm per sticker) where clicking
    any box (#1 to #8) places or removes the sticker so half-used sheets can be reused,
    and both Ctrl+P and Print Selected show the sticker sheet boxes cleanly on 1 A4 page.
    """
    item_json = json.dumps(sticker_item)
    enabled_json = json.dumps(sorted(list(set(enabled_box_indices))))

    component_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8" />
    <style>
        * {{
            box-sizing: border-box;
        }}
        body {{
            margin: 0;
            padding: 6px 0 12px 0;
            font-family: 'Segoe UI', Arial, sans-serif;
            background: transparent;
        }}
        .top-bar {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            margin-bottom: 10px;
            padding: 9px 14px;
            background: #f8fafc;
            border-radius: 8px;
            border: 1px solid #cbd5e1;
        }}
        .top-bar .info {{
            font-size: 13px;
            color: #0f172a;
            font-weight: 600;
        }}
        .top-bar .btn-group {{
            display: flex;
            gap: 8px;
        }}
        button.action-btn {{
            border: none;
            border-radius: 6px;
            padding: 7px 14px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
        }}
        .btn-clear {{
            background: #e2e8f0;
            color: #1e293b;
        }}
        .btn-fill {{
            background: #dbeafe;
            color: #1d4ed8;
        }}
        .btn-print {{
            background: #16a34a;
            color: #ffffff;
        }}
        .sheet-wrapper {{
            width: 100%;
            max-width: 660px;
            aspect-ratio: 210 / 280;
            border: 1px solid #cbd5e1;
            background: #ffffff;
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            grid-template-rows: repeat(4, 1fr);
            box-shadow: 0 3px 12px rgba(15, 23, 42, 0.08);
            border-radius: 4px;
        }}
        .box-cell {{
            border: 1.5px dashed #94a3b8;
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 4px;
            cursor: pointer;
            position: relative;
            user-select: none;
            transition: background 0.12s ease;
        }}
        .box-cell:hover {{
            background: #f0fdf4;
            border-color: #16a34a;
        }}
        .box-cell.selected {{
            border: 2px solid #15803d;
            background: #ffffff;
        }}
        .box-num {{
            position: absolute;
            top: 4px;
            left: 6px;
            font-size: 11px;
            color: #475569;
            font-weight: 700;
            background: rgba(255,255,255,0.9);
            padding: 1px 5px;
            border-radius: 3px;
        }}
        .box-empty-hint {{
            font-size: 12px;
            color: #64748b;
            font-weight: 500;
        }}
        .sticker-img {{
            width: 98%;
            height: 96%;
            object-fit: contain;
        }}
        @media print {{
            @page {{
                size: A4 portrait;
                margin: 0;
            }}
            html, body {{
                margin: 0 !important;
                padding: 0 !important;
                width: 210mm !important;
                height: 294mm !important;
                background: #ffffff !important;
            }}
            .top-bar {{
                display: none !important;
            }}
            .sheet-wrapper {{
                width: 210mm !important;
                max-width: 210mm !important;
                height: 280mm !important;
                aspect-ratio: auto !important;
                margin: {top_offset_mm}mm 0 0 {left_offset_mm}mm !important;
                border: 1px solid #cbd5e1 !important;
                box-shadow: none !important;
                border-radius: 0 !important;
                grid-template-columns: repeat(2, 105mm) !important;
                grid-template-rows: repeat(4, 70mm) !important;
            }}
            .box-cell {{
                width: 105mm !important;
                height: 70mm !important;
                border: 1px dashed #cbd5e1 !important;
                padding: 1mm !important;
            }}
            .box-cell.selected {{
                border: 1.5px solid #334155 !important;
            }}
            .box-cell:not(.selected) img {{
                display: none !important;
            }}
            .box-num, .box-empty-hint {{
                display: none !important;
            }}
            .sticker-img {{
                width: 103mm !important;
                height: 68mm !important;
            }}
        }}
    </style>
    </head>
    <body>
        <div class="top-bar">
            <div class="info" id="selectionSummary8">Selected: 0 / 8 — Click any box (#1–#8) to add/remove</div>
            <div class="btn-group">
                <button type="button" class="action-btn btn-fill" onclick="fillAllBoxes8()">Select All 8</button>
                <button type="button" class="action-btn btn-clear" onclick="clearAllBoxes8()">Clear All</button>
                <button type="button" class="action-btn btn-print" onclick="triggerSinglePagePrint8()">🖨️ Print Selected (1 Page)</button>
            </div>
        </div>

        <div class="sheet-wrapper" id="stickerSheet8"></div>

        <script>
            const stickerItem = {item_json};
            let selectedSet8 = new Set({enabled_json});
            const topOff8 = {top_offset_mm};
            const leftOff8 = {left_offset_mm};

            function updateSummary8() {{
                const arr = Array.from(selectedSet8).sort((a, b) => a - b);
                const labelText = arr.length > 0 ? "Boxes #" + arr.join(", #") : "None";
                document.getElementById("selectionSummary8").innerText =
                    "Selected: " + arr.length + " / 8 (" + labelText + ") — Click any box to toggle";
            }}

            function renderSheet8() {{
                const sheet = document.getElementById("stickerSheet8");
                sheet.innerHTML = "";

                for (let i = 1; i <= 8; i++) {{
                    const isActive = selectedSet8.has(i) && stickerItem !== null;

                    const cell = document.createElement("div");
                    cell.className = "box-cell" + (isActive ? " selected" : "");
                    cell.onclick = function() {{
                        if (selectedSet8.has(i)) {{
                            selectedSet8.delete(i);
                        }} else {{
                            selectedSet8.add(i);
                        }}
                        renderSheet8();
                    }};

                    const numTag = document.createElement("span");
                    numTag.className = "box-num";
                    numTag.innerText = "#" + i;
                    cell.appendChild(numTag);

                    if (isActive) {{
                        const imgEl = document.createElement("img");
                        imgEl.className = "sticker-img";
                        imgEl.src = "data:image/png;base64," + stickerItem.b64;
                        cell.appendChild(imgEl);
                    }} else {{
                        const hintEl = document.createElement("span");
                        hintEl.className = "box-empty-hint";
                        hintEl.innerText = "+ Click to Add";
                        cell.appendChild(hintEl);
                    }}

                    sheet.appendChild(cell);
                }}
                updateSummary8();
            }}

            function fillAllBoxes8() {{
                for (let i = 1; i <= 8; i++) selectedSet8.add(i);
                renderSheet8();
            }}

            function clearAllBoxes8() {{
                selectedSet8.clear();
                renderSheet8();
            }}

            function triggerSinglePagePrint8() {{
                let printableCount = 0;
                let cellsMarkup = "";

                for (let i = 1; i <= 8; i++) {{
                    if (selectedSet8.has(i) && stickerItem) {{
                        printableCount += 1;
                        cellsMarkup += '<div class="cell active"><img src="data:image/png;base64,' + stickerItem.b64 + '" /></div>';
                    }} else {{
                        cellsMarkup += '<div class="cell"></div>';
                    }}
                }}

                if (printableCount === 0) {{
                    alert("Pehle kam se kam 1 sticker box select karein.");
                    return;
                }}

                const printWin = window.open("", "_blank", "width=850,height=1100");
                if (!printWin) {{
                    alert("Browser ne popup block kiya hai. Please allow popups for this site ya Download 8-Sticker A4 Print File (.html) use karein.");
                    return;
                }}

                printWin.document.open();
                printWin.document.write(`
                    <!DOCTYPE html>
                    <html>
                    <head>
                        <meta charset="utf-8" />
                        <title>A4 8-Sticker Print Sheet (105mm x 70mm)</title>
                        <style>
                            @page {{
                                size: A4 portrait;
                                margin: 0;
                            }}
                            * {{
                                box-sizing: border-box;
                            }}
                            html, body {{
                                margin: 0;
                                padding: 0;
                                width: 210mm;
                                height: 294mm;
                                background: #ffffff;
                            }}
                            .sheet {{
                                width: 210mm;
                                height: 280mm;
                                margin: ${{topOff8}}mm 0 0 ${{leftOff8}}mm;
                                border: 1px solid #cbd5e1;
                                display: grid;
                                grid-template-columns: repeat(2, 105mm);
                                grid-template-rows: repeat(4, 70mm);
                            }}
                            .cell {{
                                width: 105mm;
                                height: 70mm;
                                border: 1px dashed #cbd5e1;
                                display: flex;
                                justify-content: center;
                                align-items: center;
                                padding: 1mm;
                            }}
                            .cell.active {{
                                border: 1.5px solid #334155;
                            }}
                            .cell img {{
                                width: 103mm;
                                height: 68mm;
                                object-fit: contain;
                            }}
                        </style>
                    </head>
                    <body>
                        <div class="sheet">${{cellsMarkup}}</div>
                        <script>
                            window.onload = function() {{
                                setTimeout(function() {{
                                    window.focus();
                                    window.print();
                                }}, 250);
                            }};
                        <\/script>
                    </body>
                    </html>
                `);
                printWin.document.close();
            }}

            renderSheet8();
        </script>
    </body>
    </html>
    """
    html(component_html, height=1060)


def render_clickable_vendor_sticker(item, key_prefix="vendor_click", top_offset_mm=8.5, left_offset_mm=0.0):
    """Renders a single 105mm x 70mm custom sticker card that prints directly on click."""
    if not item:
        return
    payload = json.dumps(item)
    comp_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8" />
    <style>
        * {{
            box-sizing: border-box;
        }}
        body {{
            margin: 0;
            padding: 2px 0 4px 0;
            font-family: 'Segoe UI', Arial, sans-serif;
            background: transparent;
        }}
        .sticker-card {{
            max-width: 420px;
            border: 1.5px solid #cbd5e1;
            border-radius: 8px;
            padding: 8px 10px;
            background: #ffffff;
            cursor: pointer;
            transition: all 0.14s ease;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.05);
        }}
        .sticker-card:hover {{
            border-color: #16a34a;
            background: #f0fdf4;
            transform: translateY(-1px);
            box-shadow: 0 4px 10px rgba(22, 163, 74, 0.14);
        }}
        .sticker-card img {{
            width: 100%;
            height: auto;
            display: block;
            border-radius: 4px;
            border: 1px solid #e2e8f0;
        }}
        .card-meta {{
            margin-top: 7px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            font-size: 12px;
            color: #334155;
            font-weight: 600;
        }}
        .print-badge {{
            background: #dcfce7;
            color: #166534;
            padding: 3px 9px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 700;
            white-space: nowrap;
        }}
    </style>
    </head>
    <body>
        <div class="sticker-card" id="card_{key_prefix}" onclick="printVendorOne()">
            <img id="img_{key_prefix}" src="" />
            <div class="card-meta">
                <span id="meta_{key_prefix}"></span>
                <span class="print-badge">Click to Print (105×70mm)</span>
            </div>
        </div>
        <script>
            const vItem_{key_prefix} = {payload};
            const topOffV_{key_prefix} = {top_offset_mm};
            const leftOffV_{key_prefix} = {left_offset_mm};
            document.getElementById("img_{key_prefix}").src = "data:image/png;base64," + vItem_{key_prefix}.b64;
            document.getElementById("meta_{key_prefix}").innerText = "ID: " + vItem_{key_prefix}.barcode;

            function printVendorOne() {{
                const win = window.open("", "_blank", "width=850,height=1100");
                if (!win) {{
                    alert("Browser ne popup block kiya hai. Please allow popups for this site.");
                    return;
                }}
                win.document.open();
                win.document.write(`
                    <!DOCTYPE html>
                    <html>
                    <head>
                        <meta charset="utf-8" />
                        <title>${{vItem_{key_prefix}.name}}</title>
                        <style>
                            @page {{
                                size: A4 portrait;
                                margin: 0;
                            }}
                            * {{
                                box-sizing: border-box;
                            }}
                            html, body {{
                                margin: 0;
                                padding: 0;
                                width: 210mm;
                                height: 294mm;
                                background: #ffffff;
                            }}
                            .sheet {{
                                width: 210mm;
                                height: 280mm;
                                margin: ${{topOffV_{key_prefix}}}mm 0 0 ${{leftOffV_{key_prefix}}}mm;
                                border: 1px solid #cbd5e1;
                                display: grid;
                                grid-template-columns: repeat(2, 105mm);
                                grid-template-rows: repeat(4, 70mm);
                            }}
                            .cell {{
                                width: 105mm;
                                height: 70mm;
                                border: 1px dashed #cbd5e1;
                                display: flex;
                                justify-content: center;
                                align-items: center;
                                padding: 1mm;
                            }}
                            .cell.active {{
                                border: 1.5px solid #334155;
                            }}
                            .cell img {{
                                width: 103mm;
                                height: 68mm;
                                object-fit: contain;
                            }}
                        </style>
                    </head>
                    <body>
                        <div class="sheet">
                            <div class="cell active">
                                <img src="data:image/png;base64,${{vItem_{key_prefix}.b64}}" />
                            </div>
                        </div>
                        <script>
                            window.onload = function() {{
                                setTimeout(function() {{
                                    window.focus();
                                    window.print();
                                }}, 250);
                            }};
                        <\/script>
                    </body>
                    </html>
                `);
                win.document.close();
            }}
        </script>
    </body>
    </html>
    """
    html(comp_html, height=325)


def build_a4_24_grid_html(slots_data, top_offset_mm=12.0, left_offset_mm=9.75, auto_print=False):
    """slots_data: list of 24 dicts {'name','barcode','b64'} or None (3 cols x 8 rows, 63.5mm x 33.9mm)."""
    cells_html = []
    for idx in range(24):
        slot = slots_data[idx]
        if slot:
            cells_html.append(
                f"""
                <div class="label-cell active">
                    <img src="data:image/png;base64,{slot['b64']}" />
                </div>
                """
            )
        else:
            cells_html.append('<div class="label-cell blank-cell"></div>')

    grid_body = "\n".join(cells_html)
    print_script = (
        """
        <script>
            window.onload = function() {
                setTimeout(function() {
                    window.print();
                }, 300);
            };
        </script>
        """
        if auto_print
        else ""
    )

    return f"""
    <html>
    <head>
        <meta charset="utf-8" />
        <title>A4 24-Sticker Sheet (63.5mm x 33.9mm)</title>
        <style>
            @page {{
                size: A4 portrait;
                margin: 0;
            }}
            * {{
                box-sizing: border-box;
                page-break-inside: avoid;
                break-inside: avoid;
            }}
            html, body {{
                margin: 0;
                padding: 0;
                width: 210mm;
                height: 294mm;
                background: #ffffff;
            }}
            .a4-sheet {{
                width: 190.5mm;
                height: 271.2mm;
                margin: {top_offset_mm}mm 0 0 {left_offset_mm}mm;
                border: 1px solid #cbd5e1;
                background: white;
                display: grid;
                grid-template-columns: repeat(3, 63.5mm);
                grid-template-rows: repeat(8, 33.9mm);
                page-break-after: avoid;
                break-after: avoid;
            }}
            .label-cell {{
                width: 63.5mm;
                height: 33.9mm;
                border: 1px dashed #cbd5e1;
                display: flex;
                justify-content: center;
                align-items: center;
                padding: 0.4mm;
            }}
            .label-cell.active {{
                border: 1.5px solid #334155;
            }}
            .label-cell img {{
                width: 62.7mm;
                height: 33.1mm;
                object-fit: contain;
            }}
        </style>
    </head>
    <body>
        <div class="a4-sheet">
            {grid_body}
        </div>
        {print_script}
    </body>
    </html>
    """


def render_interactive_24_sheet_and_print(
    items_catalog,
    box_item_map,
    enabled_box_indices,
    default_brush_key=None,
    top_offset_mm=12.0,
    left_offset_mm=9.75,
):
    """
    Renders an interactive 24-box (3x8) A4 sticker sheet (63.5mm x 33.9mm per sticker) where clicking
    any box (#1 to #24) places or removes the sticker, and BOTH Ctrl+P and Print Selected show
    the sticker sheet boxes cleanly on 1 A4 page.
    """
    catalog_json = json.dumps(items_catalog)
    box_map_json = json.dumps(box_item_map)
    enabled_json = json.dumps(sorted(list(set(enabled_box_indices))))
    fallback_key = default_brush_key or (next(iter(items_catalog.keys())) if items_catalog else "")
    brush_json = json.dumps(fallback_key)

    component_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8" />
    <style>
        * {{
            box-sizing: border-box;
        }}
        body {{
            margin: 0;
            padding: 6px 0 12px 0;
            font-family: 'Segoe UI', Arial, sans-serif;
            background: transparent;
        }}
        .top-bar {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            margin-bottom: 10px;
            padding: 9px 14px;
            background: #f8fafc;
            border-radius: 8px;
            border: 1px solid #cbd5e1;
        }}
        .top-bar .info {{
            font-size: 13px;
            color: #0f172a;
            font-weight: 600;
        }}
        .brush-bar {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 8px;
            margin-bottom: 10px;
            padding: 8px 12px;
            background: #eff6ff;
            border: 1px solid #bfdbfe;
            border-radius: 8px;
            font-size: 12px;
            color: #1e3a8a;
            font-weight: 600;
        }}
        .brush-bar select {{
            padding: 5px 8px;
            border-radius: 6px;
            border: 1px solid #93c5fd;
            font-size: 12px;
            font-weight: 600;
            color: #0f172a;
            background: #ffffff;
            max-width: 340px;
        }}
        .top-bar .btn-group {{
            display: flex;
            gap: 8px;
        }}
        button.action-btn {{
            border: none;
            border-radius: 6px;
            padding: 7px 14px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
        }}
        .btn-clear {{
            background: #e2e8f0;
            color: #1e293b;
        }}
        .btn-print {{
            background: #16a34a;
            color: #ffffff;
        }}
        .sheet-wrapper {{
            width: 100%;
            max-width: 720px;
            aspect-ratio: 210 / 297;
            border: 1px solid #cbd5e1;
            background: #ffffff;
            padding: 4.04% 4.64%;
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            grid-template-rows: repeat(8, 1fr);
            box-shadow: 0 3px 12px rgba(15, 23, 42, 0.08);
            border-radius: 4px;
        }}
        .box-cell {{
            border: 1.5px dashed #94a3b8;
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 2px;
            cursor: pointer;
            position: relative;
            user-select: none;
            transition: background 0.12s ease;
        }}
        .box-cell:hover {{
            background: #f0fdf4;
            border-color: #16a34a;
        }}
        .box-cell.selected {{
            border: 1.5px solid #15803d;
            background: #ffffff;
        }}
        .box-num {{
            position: absolute;
            top: 2px;
            left: 4px;
            font-size: 9px;
            color: #475569;
            font-weight: 700;
            background: rgba(255,255,255,0.9);
            padding: 0 3px;
            border-radius: 2px;
        }}
        .box-empty-hint {{
            font-size: 10px;
            color: #64748b;
            font-weight: 500;
        }}
        .sticker-img {{
            width: 98%;
            height: 95%;
            object-fit: contain;
        }}
        @media print {{
            @page {{
                size: A4 portrait;
                margin: 0;
            }}
            html, body {{
                margin: 0 !important;
                padding: 0 !important;
                width: 210mm !important;
                height: 294mm !important;
                background: #ffffff !important;
            }}
            .brush-bar, .top-bar {{
                display: none !important;
            }}
            .sheet-wrapper {{
                width: 190.5mm !important;
                max-width: 190.5mm !important;
                height: 271.2mm !important;
                aspect-ratio: auto !important;
                margin: {top_offset_mm}mm 0 0 {left_offset_mm}mm !important;
                padding: 0 !important;
                border: 1px solid #cbd5e1 !important;
                box-shadow: none !important;
                border-radius: 0 !important;
                grid-template-columns: repeat(3, 63.5mm) !important;
                grid-template-rows: repeat(8, 33.9mm) !important;
            }}
            .box-cell {{
                width: 63.5mm !important;
                height: 33.9mm !important;
                border: 1px dashed #cbd5e1 !important;
                padding: 0.4mm !important;
            }}
            .box-cell.selected {{
                border: 1.5px solid #334155 !important;
            }}
            .box-cell:not(.selected) img {{
                display: none !important;
            }}
            .box-num, .box-empty-hint {{
                display: none !important;
            }}
            .sticker-img {{
                width: 62.7mm !important;
                height: 33.1mm !important;
            }}
        }}
    </style>
    </head>
    <body>
        <div class="brush-bar">
            <span>🎯 Click karne par kaunsa sticker lage:</span>
            <select id="activeBrushSelect" onchange="onBrushChange()"></select>
            <span>(Kisi bhi box #1–#24 par seedha click karein)</span>
        </div>

        <div class="top-bar">
            <div class="info" id="selectionSummary">Selected: 0 / 24 — Click any box (#1–#24) to add/remove</div>
            <div class="btn-group">
                <button type="button" class="action-btn btn-clear" onclick="clearAllBoxes()">Clear Boxes</button>
                <button type="button" class="action-btn btn-print" onclick="triggerSinglePagePrint()">🖨️ Print Selected (1 Page)</button>
            </div>
        </div>

        <div class="sheet-wrapper" id="stickerSheet"></div>

        <script>
            const catalog = {catalog_json};
            const boxItemMap = Object.assign({{}}, {box_map_json});
            let selectedSet = new Set({enabled_json});
            let activeBrushKey = {brush_json};
            const topOff24 = {top_offset_mm};
            const leftOff24 = {left_offset_mm};

            function initBrushDropdown() {{
                const sel = document.getElementById("activeBrushSelect");
                sel.innerHTML = "";
                const keys = Object.keys(catalog);
                keys.forEach(function(k) {{
                    const opt = document.createElement("option");
                    opt.value = k;
                    opt.text = catalog[k].name.toUpperCase() + " (" + catalog[k].barcode + ")";
                    if (k === activeBrushKey) opt.selected = true;
                    sel.appendChild(opt);
                }});
                if (!activeBrushKey && keys.length > 0) {{
                    activeBrushKey = keys[0];
                }}
            }}

            function onBrushChange() {{
                const sel = document.getElementById("activeBrushSelect");
                activeBrushKey = sel.value;
            }}

            function getItemForBox(boxNum) {{
                const key = boxItemMap[String(boxNum)];
                return (key && catalog[key]) ? catalog[key] : null;
            }}

            function updateSummary() {{
                const arr = Array.from(selectedSet).sort((a, b) => a - b);
                const labelText = arr.length > 0 ? "Boxes #" + arr.join(", #") : "None";
                document.getElementById("selectionSummary").innerText =
                    "Selected: " + arr.length + " / 24 (" + labelText + ") — Click any box to toggle";
            }}

            function renderSheet() {{
                const sheet = document.getElementById("stickerSheet");
                sheet.innerHTML = "";

                for (let i = 1; i <= 24; i++) {{
                    const item = getItemForBox(i);
                    const isActive = selectedSet.has(i) && item !== null;

                    const cell = document.createElement("div");
                    cell.className = "box-cell" + (isActive ? " selected" : "");
                    cell.onclick = function() {{
                        if (selectedSet.has(i)) {{
                            selectedSet.delete(i);
                        }} else {{
                            if (activeBrushKey && catalog[activeBrushKey]) {{
                                boxItemMap[String(i)] = activeBrushKey;
                                selectedSet.add(i);
                            }}
                        }}
                        renderSheet();
                    }};

                    const numTag = document.createElement("span");
                    numTag.className = "box-num";
                    numTag.innerText = "#" + i;
                    cell.appendChild(numTag);

                    if (isActive) {{
                        const imgEl = document.createElement("img");
                        imgEl.className = "sticker-img";
                        imgEl.src = "data:image/png;base64," + item.b64;
                        cell.appendChild(imgEl);
                    }} else {{
                        const hintEl = document.createElement("span");
                        hintEl.className = "box-empty-hint";
                        hintEl.innerText = "+ Add";
                        cell.appendChild(hintEl);
                    }}

                    sheet.appendChild(cell);
                }}
                updateSummary();
            }}

            function clearAllBoxes() {{
                selectedSet.clear();
                renderSheet();
            }}

            function triggerSinglePagePrint() {{
                let printableCount = 0;
                let cellsMarkup = "";

                for (let i = 1; i <= 24; i++) {{
                    const item = getItemForBox(i);
                    if (selectedSet.has(i) && item) {{
                        printableCount += 1;
                        cellsMarkup += '<div class="cell active"><img src="data:image/png;base64,' + item.b64 + '" /></div>';
                    }} else {{
                        cellsMarkup += '<div class="cell"></div>';
                    }}
                }}

                if (printableCount === 0) {{
                    alert("Pehle kam se kam 1 active sticker box select karein.");
                    return;
                }}

                const printWin = window.open("", "_blank", "width=850,height=1100");
                if (!printWin) {{
                    alert("Browser ne popup block kiya hai. Please allow popups for this site ya Download 1-Page A4 Print File (.html) use karein.");
                    return;
                }}

                printWin.document.open();
                printWin.document.write(`
                    <!DOCTYPE html>
                    <html>
                    <head>
                        <meta charset="utf-8" />
                        <title>Sticker Print Sheet</title>
                        <style>
                            @page {{
                                size: A4 portrait;
                                margin: 0;
                            }}
                            * {{
                                box-sizing: border-box;
                            }}
                            html, body {{
                                margin: 0;
                                padding: 0;
                                width: 210mm;
                                height: 294mm;
                                background: #ffffff;
                            }}
                            .sheet {{
                                width: 190.5mm;
                                height: 271.2mm;
                                margin: ${{topOff24}}mm 0 0 ${{leftOff24}}mm;
                                border: 1px solid #cbd5e1;
                                display: grid;
                                grid-template-columns: repeat(3, 63.5mm);
                                grid-template-rows: repeat(8, 33.9mm);
                            }}
                            .cell {{
                                width: 63.5mm;
                                height: 33.9mm;
                                border: 1px dashed #cbd5e1;
                                display: flex;
                                justify-content: center;
                                align-items: center;
                                padding: 0.4mm;
                            }}
                            .cell.active {{
                                border: 1.5px solid #334155;
                            }}
                            .cell img {{
                                width: 62.7mm;
                                height: 33.1mm;
                                object-fit: contain;
                            }}
                        </style>
                    </head>
                    <body>
                        <div class="sheet">${{cellsMarkup}}</div>
                        <script>
                            window.onload = function() {{
                                setTimeout(function() {{
                                    window.focus();
                                    window.print();
                                }}, 250);
                            }};
                        <\/script>
                    </body>
                    </html>
                `);
                printWin.document.close();
            }}

            initBrushDropdown();
            renderSheet();
        </script>
    </body>
    </html>
    """
    html(component_html, height=1140)


def render_clickable_barcode_list(items_list, key_prefix="bc_click", top_offset_mm=12.0, left_offset_mm=9.75):
    """
    Renders each barcode as a clickable sticker card: clicking any sticker opens a clean
    single-sticker print window for that exact sticker (no separate 'Print Single Sticker' button).
    """
    if not items_list:
        return

    payload = json.dumps(items_list)
    comp_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8" />
    <style>
        * {{
            box-sizing: border-box;
        }}
        body {{
            margin: 0;
            padding: 4px 0 10px 0;
            font-family: 'Segoe UI', Arial, sans-serif;
            background: transparent;
        }}
        .sticker-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
            gap: 14px;
        }}
        .sticker-card {{
            border: 1.5px solid #cbd5e1;
            border-radius: 8px;
            padding: 12px;
            background: #ffffff;
            cursor: pointer;
            transition: all 0.14s ease;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.05);
        }}
        .sticker-card:hover {{
            border-color: #16a34a;
            background: #f0fdf4;
            transform: translateY(-1px);
            box-shadow: 0 4px 10px rgba(22, 163, 74, 0.14);
        }}
        .sticker-card img {{
            width: 100%;
            height: auto;
            display: block;
            border-radius: 4px;
        }}
        .card-meta {{
            margin-top: 10px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            font-size: 11px;
            color: #334155;
            font-weight: 600;
        }}
        .print-badge {{
            background: #dcfce7;
            color: #166534;
            padding: 3px 8px;
            border-radius: 999px;
            font-size: 10px;
            font-weight: 700;
            white-space: nowrap;
        }}
    </style>
    </head>
    <body>
        <div class="sticker-grid" id="grid_{key_prefix}"></div>
        <script>
            const listData_{key_prefix} = {payload};
            const container_{key_prefix} = document.getElementById("grid_{key_prefix}");
            const topOffC_{key_prefix} = {top_offset_mm};
            const leftOffC_{key_prefix} = {left_offset_mm};

            function printClickedSticker(item) {{
                const win = window.open("", "_blank", "width=750,height=600");
                if (!win) {{
                    alert("Browser ne popup block kiya hai. Please allow popups for this site.");
                    return;
                }}
                win.document.open();
                win.document.write(`
                    <!DOCTYPE html>
                    <html>
                    <head>
                        <meta charset="utf-8" />
                        <title>${{item.name}}</title>
                        <style>
                            @page {{
                                size: A4 portrait;
                                margin: 0;
                            }}
                            * {{
                                box-sizing: border-box;
                            }}
                            html, body {{
                                margin: 0;
                                padding: 0;
                                width: 210mm;
                                height: 294mm;
                                background: #ffffff;
                            }}
                            .sheet {{
                                width: 190.5mm;
                                height: 271.2mm;
                                margin: ${{topOffC_{key_prefix}}}mm 0 0 ${{leftOffC_{key_prefix}}}mm;
                                border: 1px solid #cbd5e1;
                                display: grid;
                                grid-template-columns: repeat(3, 63.5mm);
                                grid-template-rows: repeat(8, 33.9mm);
                            }}
                            .cell {{
                                width: 63.5mm;
                                height: 33.9mm;
                                border: 1px dashed #cbd5e1;
                                display: flex;
                                justify-content: center;
                                align-items: center;
                                padding: 0.4mm;
                            }}
                            .cell.active {{
                                border: 1.5px solid #334155;
                            }}
                            .cell img {{
                                width: 62.7mm;
                                height: 33.1mm;
                                object-fit: contain;
                            }}
                        </style>
                    </head>
                    <body>
                        <div class="sheet">
                            <div class="cell active">
                                <img src="data:image/png;base64,${{item.b64}}" />
                            </div>
                        </div>
                        <script>
                            window.onload = function() {{
                                setTimeout(function() {{
                                    window.focus();
                                    window.print();
                                }}, 250);
                            }};
                        <\/script>
                    </body>
                    </html>
                `);
                win.document.close();
            }}

            listData_{key_prefix}.forEach(function(item) {{
                const card = document.createElement("div");
                card.className = "sticker-card";
                card.onclick = function() {{
                    printClickedSticker(item);
                }};

                const img = document.createElement("img");
                img.src = "data:image/png;base64," + item.b64;
                card.appendChild(img);

                const meta = document.createElement("div");
                meta.className = "card-meta";
                meta.innerHTML = "<span>ID: " + item.barcode + "</span><span class='print-badge'>Click to Print</span>";
                card.appendChild(meta);

                container_{key_prefix}.appendChild(card);
            }});
        </script>
    </body>
    </html>
    """
    row_count = max(1, (len(items_list) + 2) // 3)
    comp_height = min(1400, max(225, row_count * 210 + 30))
    html(comp_html, height=comp_height)


def get_next_barcode_id():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT MAX(id) FROM inventory")
    result = c.fetchone()
    c.execute("SELECT MAX(original_id) FROM trash_bin")
    trash_max = c.fetchone()[0] or 0
    conn.close()

    max_id = max(result[0] or 0, trash_max)
    next_id = max_id + 1
    return f"{next_id:013d}"


# ---------------------------------------------------------
# SESSION STATE MANAGEMENT
# ---------------------------------------------------------
inject_print_css()

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.username = ""
    st.session_state.role = ""

if "active_custom_page_id" not in st.session_state:
    st.session_state.active_custom_page_id = None

if "show_custom_sheet_print_view" not in st.session_state:
    st.session_state.show_custom_sheet_print_view = False

if "generated_preview_item" not in st.session_state:
    st.session_state.generated_preview_item = None

if "vendor_sticker_preview" not in st.session_state:
    st.session_state.vendor_sticker_preview = None

if st.session_state.logged_in:
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT force_logout FROM users WHERE username = ?", (st.session_state.username,))
    res = c.fetchone()
    conn.close()
    if res and res[0] == 1:
        st.session_state.logged_in = False
        st.session_state.username = ""
        st.session_state.role = ""
        st.warning("⚠️ Aapko Admin dwara force logout kar diya gaya hai.")
        st.rerun()

# ---------------------------------------------------------
# LOGIN SCREEN
# ---------------------------------------------------------
if not st.session_state.logged_in:
    st.title("🔐 Raut Enterprise - Login")
    st.write("Apna Username aur Password darj karke login karein.")

    with st.form("login_form"):
        u_input = st.text_input("Username")
        p_input = st.text_input("Password", type="password")
        submit_btn = st.form_submit_button("Login")

        if submit_btn:
            conn = get_db_connection()
            c = conn.cursor()
            c.execute(
                "SELECT username, role FROM users WHERE username = ? AND password = ?",
                (u_input, p_input),
            )
            user = c.fetchone()
            if user:
                username, role = user
                c.execute("UPDATE users SET force_logout = 0 WHERE username = ?", (username,))
                conn.commit()
            conn.close()

            if user:
                username, role = user
                st.session_state.logged_in = True
                st.session_state.username = username
                st.session_state.role = role
                log_activity(username, "LOGIN", f"User {username} logged in successfully.")
                st.success("Login Successful!")
                st.rerun()
            else:
                st.error("❌ Galat Username ya Password!")

# ---------------------------------------------------------
# MAIN APPLICATION WORKFLOW
# ---------------------------------------------------------
else:
    st.sidebar.title("Raut Enterprise")
    st.sidebar.write(f"Logged in: **{st.session_state.username}** ({st.session_state.role})")

    if st.sidebar.button("Logout"):
        log_activity(st.session_state.username, "LOGOUT", f"User {st.session_state.username} logged out.")
        st.session_state.logged_in = False
        st.session_state.username = ""
        st.session_state.role = ""
        st.rerun()

    if st.session_state.role == "Admin":
        menu = st.sidebar.radio(
            "Navigation",
            [
                "📊 Inventory Dashboard",
                "📊 Excel Sheet & Notes",
                "📦 Barcode Folder",
                "🏷️ Vendor Barcode Folder",
                "📂 App Downloaded History",
                "♻️ Trash / Bin Folder",
                "📜 Activity Audit Logs",
                "⚙️ Manage Employee Access",
            ],
        )
    else:
        menu = st.sidebar.radio(
            "Navigation",
            [
                "📊 Inventory Dashboard",
                "📊 Excel Sheet & Notes",
                "📦 Barcode Folder",
                "🏷️ Vendor Barcode Folder",
                "📂 App Downloaded History",
                "♻️ Trash / Bin Folder",
            ],
        )

    # --- SECTION 0: INVENTORY DASHBOARD ---
    if menu == "📊 Inventory Dashboard":
        st.title("📊 Raut Enterprise - Summary Dashboard")
        st.write("Yahan aapko poori inventory ka quick overview mil jayega.")
        st.markdown("---")

        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM inventory")
        total_inv = c.fetchone()[0]

        c.execute("SELECT COUNT(*) FROM vendor_barcodes")
        total_vendor = c.fetchone()[0]

        c.execute("SELECT COUNT(*) FROM trash_bin")
        total_trash = c.fetchone()[0]

        c.execute("SELECT COUNT(*) FROM downloaded_history")
        total_history = c.fetchone()[0]
        conn.close()

        col_d1, col_d2, col_d3, col_d4 = st.columns(4)
        with col_d1:
            st.metric(label="📦 App Products", value=total_inv)
        with col_d2:
            st.metric(label="🏷️ Saved Vendor Barcodes", value=total_vendor)
        with col_d3:
            st.metric(label="♻️ Items in Trash", value=total_trash)
        with col_d4:
            st.metric(label="📥 Downloaded Records", value=total_history)

        st.markdown("---")
        st.subheader("💡 Quick Actions & CSV Backup")

        conn = get_db_connection()
        full_df = pd.read_sql_query("SELECT id, item_name, barcode_id, price, slot_category FROM inventory ORDER BY id DESC", conn)
        conn.close()

        if not full_df.empty:
            csv_export = full_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="📥 Download Full Inventory CSV Report",
                data=csv_export,
                file_name="raut_full_inventory_report.csv",
                mime="text/csv",
            )
        else:
            st.info("Export karne ke liye inventory mein koi items nahi hain.")

    # --- SECTION 0.5: MULTI-PAGE EXCEL SHEETS + DYNAMIC COLUMNS + LOWER TABLE ---
    elif menu == "📊 Excel Sheet & Notes":
        st.title("📊 Excel Sheets")

        conn = get_db_connection()
        pages_df = pd.read_sql_query(
            "SELECT id, page_name, description_text, extra_columns_json FROM custom_pages ORDER BY id ASC",
            conn,
        )
        conn.close()

        if pages_df.empty:
            conn = get_db_connection()
            c = conn.cursor()
            c.execute(
                "INSERT INTO custom_pages (page_name, description_text, extra_columns_json, updated_by) VALUES (?, ?, ?, ?)",
                ("Page 1 - Main Sheet", "", "[]", st.session_state.username),
            )
            conn.commit()
            pages_df = pd.read_sql_query(
                "SELECT id, page_name, description_text, extra_columns_json FROM custom_pages ORDER BY id ASC",
                conn,
            )
            conn.close()

        page_map = {str(r["page_name"]): int(r["id"]) for _, r in pages_df.iterrows()}
        page_names = list(page_map.keys())

        default_idx = 0
        if st.session_state.active_custom_page_id in page_map.values():
            for idx, pname in enumerate(page_names):
                if page_map[pname] == st.session_state.active_custom_page_id:
                    default_idx = idx
                    break

        col_p_sel, col_p_add = st.columns([2, 2])
        with col_p_sel:
            selected_page_name = st.selectbox(
                "📄 Page / Sheet Chunein",
                page_names,
                index=default_idx,
                key="custom_page_selector",
            )
            active_page_id = page_map[selected_page_name]
            if st.session_state.active_custom_page_id != active_page_id:
                st.session_state.active_custom_page_id = active_page_id
                st.session_state.show_custom_sheet_print_view = False

        with col_p_add:
            with st.form("create_new_custom_page_form", clear_on_submit=True):
                new_p_name = st.text_input("➕ Naya Page / Sheet Name", placeholder="e.g. Page 2 - Rate List")
                create_p_btn = st.form_submit_button("➕ Naya Page Banayein")
                if create_p_btn:
                    clean_p = new_p_name.strip()
                    if clean_p:
                        try:
                            conn = get_db_connection()
                            c = conn.cursor()
                            c.execute(
                                "INSERT INTO custom_pages (page_name, description_text, extra_columns_json, updated_by) VALUES (?, ?, ?, ?)",
                                (clean_p, "", "[]", st.session_state.username),
                            )
                            new_pid = c.lastrowid
                            conn.commit()
                            conn.close()
                            st.session_state.active_custom_page_id = new_pid
                            st.session_state.show_custom_sheet_print_view = False
                            log_activity(st.session_state.username, "CREATE_SHEET_PAGE", f"Created sheet page: {clean_p}")
                            st.success(f"✅ Naya page '{clean_p}' ban gaya!")
                            st.rerun()
                        except sqlite3.IntegrityError:
                            st.error("⚠️ Is naam ka page pehle se maujood hai.")
                    else:
                        st.warning("Page ka naam likhein.")

        if len(page_names) > 1:
            with st.expander("🗑️ Current Page Delete Karein"):
                st.warning(f"'{selected_page_name}' page aur uski rows delete ho jayengi.")
                if st.button("❌ Delete This Page", key="delete_current_custom_page"):
                    conn = get_db_connection()
                    c = conn.cursor()
                    c.execute("DELETE FROM custom_sheet_rows WHERE page_id = ?", (active_page_id,))
                    c.execute("DELETE FROM custom_pages WHERE id = ?", (active_page_id,))
                    conn.commit()
                    conn.close()
                    st.session_state.active_custom_page_id = None
                    st.session_state.show_custom_sheet_print_view = False
                    log_activity(st.session_state.username, "DELETE_SHEET_PAGE", f"Deleted sheet page: {selected_page_name}")
                    st.success("✅ Page delete ho gaya!")
                    st.rerun()

        st.markdown("---")

        conn = get_db_connection()
        c = conn.cursor()
        c.execute(
            "SELECT description_text, extra_columns_json FROM custom_pages WHERE id = ?",
            (active_page_id,),
        )
        p_meta_row = c.fetchone()
        curr_desc = p_meta_row[0] if p_meta_row else ""
        curr_extra_cols = _parse_extra_columns(p_meta_row[1] if p_meta_row else "[]")
        sheet_df = _load_sheet_dataframe(conn, active_page_id, curr_extra_cols)
        conn.close()

        # Add / Remove Custom Column controls
        with st.expander("➕ Column Add / Remove Karein (Is Sheet Ke Liye)", expanded=False):
            col_add_in, col_add_btn = st.columns([3, 1])
            with col_add_in:
                new_col_input = st.text_input(
                    "Naya Column Name",
                    placeholder="e.g. Rate, Rack No, Batch, Remark",
                    key=f"new_col_name_input_{active_page_id}",
                )
            with col_add_btn:
                st.write("")
                st.write("")
                if st.button("➕ Add Column", key=f"add_col_btn_{active_page_id}"):
                    clean_col = new_col_input.strip()
                    if not clean_col:
                        st.warning("Column ka naam likhein.")
                    elif clean_col in ("id", "product", "price", "extra_info", "history_note") or clean_col in curr_extra_cols:
                        st.warning("Yeh column naam pehle se maujood ya reserved hai.")
                    else:
                        live_before_add = _extract_live_editor_df(active_page_id, sheet_df)
                        updated_cols = curr_extra_cols + [clean_col]
                        conn = get_db_connection()
                        cur = conn.cursor()
                        cur.execute(
                            """
                            UPDATE custom_pages
                            SET extra_columns_json = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                            WHERE id = ?
                            """,
                            (json.dumps(updated_cols), st.session_state.username, active_page_id),
                        )
                        if not live_before_add.empty:
                            cur.execute("DELETE FROM custom_sheet_rows WHERE page_id = ?", (active_page_id,))
                            for _, r in live_before_add.iterrows():
                                p_val = str(r.get("product") or "").strip()
                                h_val = str(r.get("history_note") or "").strip()
                                pr_val = str(r.get("price") or "").strip()
                                ex_val = str(r.get("extra_info") or "").strip()
                                row_ex_map = {
                                    col_k: str(r.get(col_k) or "").strip()
                                    for col_k in updated_cols
                                }
                                if any([p_val, h_val, pr_val, ex_val] + list(row_ex_map.values())):
                                    cur.execute(
                                        """
                                        INSERT INTO custom_sheet_rows
                                        (page_id, product, history_note, price, extra_info, extra_data_json, updated_by)
                                        VALUES (?, ?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            active_page_id,
                                            p_val,
                                            h_val,
                                            pr_val,
                                            ex_val,
                                            json.dumps(row_ex_map),
                                            st.session_state.username,
                                        ),
                                    )
                        conn.commit()
                        conn.close()
                        log_activity(st.session_state.username, "ADD_SHEET_COLUMN", f"Added column '{clean_col}' on '{selected_page_name}'.")
                        st.success(f"✅ Column '{clean_col}' add ho gaya!")
                        st.rerun()

            if curr_extra_cols:
                col_rem_sel, col_rem_btn = st.columns([3, 1])
                with col_rem_sel:
                    col_to_remove = st.selectbox(
                        "Extra Column Hatayein",
                        curr_extra_cols,
                        key=f"remove_col_select_{active_page_id}",
                    )
                with col_rem_btn:
                    st.write("")
                    st.write("")
                    if st.button("🗑️ Remove Column", key=f"remove_col_btn_{active_page_id}"):
                        live_before_rem = _extract_live_editor_df(active_page_id, sheet_df)
                        updated_cols = [c_name for c_name in curr_extra_cols if c_name != col_to_remove]
                        conn = get_db_connection()
                        cur = conn.cursor()
                        cur.execute(
                            """
                            UPDATE custom_pages
                            SET extra_columns_json = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                            WHERE id = ?
                            """,
                            (json.dumps(updated_cols), st.session_state.username, active_page_id),
                        )
                        if not live_before_rem.empty:
                            cur.execute("DELETE FROM custom_sheet_rows WHERE page_id = ?", (active_page_id,))
                            for _, r in live_before_rem.iterrows():
                                p_val = str(r.get("product") or "").strip()
                                h_val = str(r.get("history_note") or "").strip()
                                pr_val = str(r.get("price") or "").strip()
                                ex_val = str(r.get("extra_info") or "").strip()
                                row_ex_map = {
                                    col_k: str(r.get(col_k) or "").strip()
                                    for col_k in updated_cols
                                }
                                if any([p_val, h_val, pr_val, ex_val] + list(row_ex_map.values())):
                                    cur.execute(
                                        """
                                        INSERT INTO custom_sheet_rows
                                        (page_id, product, history_note, price, extra_info, extra_data_json, updated_by)
                                        VALUES (?, ?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            active_page_id,
                                            p_val,
                                            h_val,
                                            pr_val,
                                            ex_val,
                                            json.dumps(row_ex_map),
                                            st.session_state.username,
                                        ),
                                    )
                        conn.commit()
                        conn.close()
                        log_activity(st.session_state.username, "REMOVE_SHEET_COLUMN", f"Removed column '{col_to_remove}' on '{selected_page_name}'.")
                        st.success(f"✅ Column '{col_to_remove}' hata diya gaya!")
                        st.rerun()

        col_cfg = {
            "id": st.column_config.NumberColumn("Sr. No.", width="small"),
            "product": st.column_config.TextColumn("Description"),
            "price": st.column_config.TextColumn("Quantity", width="small"),
            "extra_info": st.column_config.TextColumn(""),
            "history_note": st.column_config.TextColumn("History"),
        }
        for c_name in curr_extra_cols:
            col_cfg[c_name] = st.column_config.TextColumn(c_name)

        edited_df = st.data_editor(
            sheet_df,
            use_container_width=True,
            num_rows="dynamic",
            height=240,
            disabled=["id"],
            column_config=col_cfg,
            key=f"manual_excel_table_{active_page_id}",
        )

        col_t1, col_t2, col_t3, col_t4 = st.columns(4)
        with col_t1:
            if st.button("💾 Save Table", type="primary", key=f"save_tbl_{active_page_id}"):
                conn = get_db_connection()
                c = conn.cursor()
                c.execute("DELETE FROM custom_sheet_rows WHERE page_id = ?", (active_page_id,))
                for _, r in edited_df.iterrows():
                    p_val = str(r.get("product") or "").strip()
                    h_val = str(r.get("history_note") or "").strip()
                    pr_val = str(r.get("price") or "").strip()
                    ex_val = str(r.get("extra_info") or "").strip()
                    row_ex_map = {
                        c_name: str(r.get(c_name) or "").strip()
                        for c_name in curr_extra_cols
                    }
                    if any([p_val, h_val, pr_val, ex_val] + list(row_ex_map.values())):
                        c.execute(
                            """
                            INSERT INTO custom_sheet_rows
                            (page_id, product, history_note, price, extra_info, extra_data_json, updated_by)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                active_page_id,
                                p_val,
                                h_val,
                                pr_val,
                                ex_val,
                                json.dumps(row_ex_map),
                                st.session_state.username,
                            ),
                        )
                conn.commit()
                conn.close()
                log_activity(st.session_state.username, "SHEET_SAVE", f"Saved table edits on page '{selected_page_name}'.")
                st.success("✅ Table save ho gaya!")
                st.rerun()

        with col_t2:
            sheet_csv = edited_df.to_csv(index=False).encode("utf-8")
            safe_fname = selected_page_name.lower().replace(" ", "_")
            st.download_button(
                label="📥 Download CSV",
                data=sheet_csv,
                file_name=f"{safe_fname}.csv",
                mime="text/csv",
                key=f"dl_csv_{active_page_id}",
            )

        with col_t3:
            if st.button("🖨️ Print Sheet", key=f"open_sheet_print_{active_page_id}"):
                st.session_state.show_custom_sheet_print_view = not st.session_state.show_custom_sheet_print_view
                st.rerun()

        with col_t4:
            if st.button("🗑️ Clear All Rows", key=f"clr_rows_{active_page_id}"):
                conn = get_db_connection()
                c = conn.cursor()
                c.execute("DELETE FROM custom_sheet_rows WHERE page_id = ?", (active_page_id,))
                conn.commit()
                conn.close()
                log_activity(st.session_state.username, "SHEET_CLEAR", f"Cleared rows on page '{selected_page_name}'.")
                st.success("✅ Is page ke saare rows delete ho gaye!")
                st.rerun()

        if not sheet_df.empty:
            with st.expander("✏️ Edit or Delete Specific Row"):
                row_options = {
                    f"Row #{int(r['id'])} — {r['product'] or '(Empty)'} | Qty: {r['price'] or '-'}": int(r["id"])
                    for _, r in sheet_df.iterrows()
                }
                sel_label = st.selectbox("Select Row", list(row_options.keys()), key=f"sel_sheet_row_{active_page_id}")
                sel_row_id = row_options[sel_label]
                curr_row = sheet_df[sheet_df["id"] == sel_row_id].iloc[0]

                e1, e2, e3 = st.columns(3)
                with e1:
                    ed_prod = st.text_input("Description", value=str(curr_row["product"] or ""), key=f"ed_prod_{active_page_id}_{sel_row_id}")
                with e2:
                    ed_price = st.text_input("Quantity", value=str(curr_row["price"] or ""), key=f"ed_price_{active_page_id}_{sel_row_id}")
                with e3:
                    ed_extra = st.text_input("", value=str(curr_row["extra_info"] or ""), key=f"ed_extra_{active_page_id}_{sel_row_id}")

                ed_custom_vals = {}
                for idx_c, c_name in enumerate(curr_extra_cols):
                    ed_custom_vals[c_name] = st.text_input(
                        c_name,
                        value=str(curr_row.get(c_name) or ""),
                        key=f"ed_dyn_{active_page_id}_{sel_row_id}_{idx_c}",
                    )

                ed_hist = str(curr_row["history_note"] or "")

                b_upd, b_del = st.columns(2)
                with b_upd:
                    if st.button("✏️ Update Selected Row", key=f"upd_row_btn_{active_page_id}_{sel_row_id}"):
                        clean_dyn_map = {k: str(v or "").strip() for k, v in ed_custom_vals.items()}
                        conn = get_db_connection()
                        c = conn.cursor()
                        c.execute(
                            """
                            UPDATE custom_sheet_rows
                            SET product = ?, history_note = ?, price = ?, extra_info = ?, extra_data_json = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                            WHERE id = ? AND page_id = ?
                            """,
                            (
                                ed_prod.strip(),
                                ed_hist.strip(),
                                ed_price.strip(),
                                ed_extra.strip(),
                                json.dumps(clean_dyn_map),
                                st.session_state.username,
                                sel_row_id,
                                active_page_id,
                            ),
                        )
                        conn.commit()
                        conn.close()
                        log_activity(st.session_state.username, "SHEET_ROW_UPDATE", f"Updated row #{sel_row_id} on '{selected_page_name}'.")
                        st.success("✅ Row update ho gaya!")
                        st.rerun()

                with b_del:
                    if st.button("❌ Delete Selected Row", key=f"del_row_btn_{active_page_id}_{sel_row_id}"):
                        conn = get_db_connection()
                        c = conn.cursor()
                        c.execute("DELETE FROM custom_sheet_rows WHERE id = ? AND page_id = ?", (sel_row_id, active_page_id))
                        conn.commit()
                        conn.close()
                        log_activity(st.session_state.username, "SHEET_ROW_DELETE", f"Deleted row #{sel_row_id} on '{selected_page_name}'.")
                        st.success("✅ Selected row delete ho gaya!")
                        st.rerun()

        st.markdown("---")
        c_h1, c_h2, c_h3 = st.columns([2.5, 1, 1])
        with c_h1:
            print_custom_heading = st.text_input(
                "✍️ Print Sheet Ki Extra Heading (Optional)",
                value="",
                placeholder="Yahan extra heading likhein ya khali chhodein...",
                key=f"custom_print_heading_{active_page_id}",
            )
        with c_h2:
            pen_blank_rows = st.number_input(
                "🖊️ Khali Rows",
                min_value=0,
                max_value=30,
                value=12,
                step=1,
                key=f"pen_blank_rows_{active_page_id}",
            )
        with c_h3:
            lower_rows_count = st.number_input(
                "📋 Neeche Table Rows",
                min_value=5,
                max_value=6,
                value=6,
                step=1,
                key=f"lower_rows_count_{active_page_id}",
            )

        parsed_lower = _parse_lower_rows_from_desc(curr_desc)
        lower_init_list = []
        for idx_l in range(int(lower_rows_count)):
            item_l = parsed_lower[idx_l] if idx_l < len(parsed_lower) and isinstance(parsed_lower[idx_l], dict) else {}
            lower_init_list.append({
                "col_a": str(item_l.get("col_a") or ""),
                "col_b": str(item_l.get("col_b") or ""),
            })
        lower_df_init = pd.DataFrame(lower_init_list)

        edited_lower_df = st.data_editor(
            lower_df_init,
            use_container_width=True,
            num_rows="fixed",
            height=240,
            column_config={
                "col_a": st.column_config.TextColumn("Bada Column", width="large"),
                "col_b": st.column_config.TextColumn("Chota Column", width="small"),
            },
            key=f"lower_blank_heading_table_{active_page_id}",
        )

        saved_lower_rows = []
        for idx_l in range(int(lower_rows_count)):
            if idx_l < len(edited_lower_df):
                r_l = edited_lower_df.iloc[idx_l]
                saved_lower_rows.append({
                    "col_a": str(r_l.get("col_a") or "").strip(),
                    "col_b": str(r_l.get("col_b") or "").strip(),
                })
            else:
                saved_lower_rows.append({"col_a": "", "col_b": ""})
        lower_json_val = json.dumps({"lower_rows": saved_lower_rows})

        col_d_save, col_d_print = st.columns(2)
        with col_d_save:
            if st.button("💾 Save Lower Table", key=f"save_desc_{active_page_id}"):
                conn = get_db_connection()
                c = conn.cursor()
                c.execute(
                    """
                    UPDATE custom_pages
                    SET description_text = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (lower_json_val, st.session_state.username, active_page_id),
                )
                conn.commit()
                conn.close()
                log_activity(st.session_state.username, "SHEET_DESC_SAVE", f"Saved lower table on page '{selected_page_name}'.")
                st.success("✅ Lower table save ho gaya!")
                st.rerun()

        with col_d_print:
            live_df_for_dl = _extract_live_editor_df(active_page_id, sheet_df)
            printable_sheet_html = build_custom_sheet_print_html(
                page_title=selected_page_name,
                df=live_df_for_dl,
                description_text=lower_json_val,
                custom_heading=print_custom_heading,
                blank_rows_count=int(pen_blank_rows),
                lower_rows_count=int(lower_rows_count),
                auto_print=False,
            )
            safe_fname = selected_page_name.lower().replace(" ", "_")
            st.download_button(
                label="📄 Download Print Sheet (.html)",
                data=printable_sheet_html.encode("utf-8"),
                file_name=f"{safe_fname}_print.html",
                mime="text/html",
                key=f"dl_print_html_{active_page_id}",
            )

        if st.session_state.show_custom_sheet_print_view:
            st.markdown("---")
            st.subheader("🖨️ Printable Sheet Preview")
            live_df_for_print = _extract_live_editor_df(active_page_id, sheet_df)
            render_inline_custom_sheet_print_panel(
                page_title=selected_page_name,
                df=live_df_for_print,
                description_text=lower_json_val,
                custom_heading=print_custom_heading,
                blank_rows_count=int(pen_blank_rows),
                lower_rows_count=int(lower_rows_count),
            )

    # --- FOLDER 1: NORMAL APP BARCODES (STORAGE, PRINT 24-STICKER, CREATE, EDIT/DELETE) ---
    elif menu == "📦 Barcode Folder":
        st.title("📦 Barcode Folder (App Barcodes)")
        st.write("Aapke normal product barcodes ka poora folder — Storage, Print (63.5×33.9mm), Generate aur Edit/Delete ek hi jagah.")
        st.markdown("---")

        b_tab_storage, b_tab_print, b_tab_create, b_tab_edit = st.tabs([
            "📦 Storage & Search",
            "🖨️ Print 24-Sticker A4",
            "➕ Generate & Save",
            "⚙️ Edit / Delete",
        ])

        with b_tab_storage:
            search_query = st.text_input("🔍 Search Products (Type Item Name or Barcode ID)...", "", key="bf_search").strip().lower()

            conn = get_db_connection()
            if search_query:
                query = "SELECT id, item_name, barcode_id, price, slot_category FROM inventory WHERE LOWER(item_name) LIKE ? OR barcode_id LIKE ? ORDER BY id DESC"
                df = pd.read_sql_query(query, conn, params=(f"%{search_query}%", f"%{search_query}%"))
            else:
                df = pd.read_sql_query("SELECT id, item_name, barcode_id, price, slot_category FROM inventory ORDER BY id DESC", conn)
            conn.close()

            if df.empty:
                st.info("Koi matching barcode nahi mila.")
            else:
                csv_data = df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="📥 Export Filtered List as CSV",
                    data=csv_data,
                    file_name="raut_filtered_inventory.csv",
                    mime="text/csv",
                    key="bf_export_csv",
                )
                st.markdown("---")

                clickable_items = []
                for _, row in df.iterrows():
                    item_name = str(row["item_name"])
                    barcode_id = str(row["barcode_id"])
                    price_val = str(row["price"] or "")
                    img_io_item = generate_custom_barcode_image(item_name, barcode_id, price_val)
                    clickable_items.append({
                        "name": item_name,
                        "barcode": barcode_id,
                        "b64": base64.b64encode(img_io_item.getvalue()).decode("utf-8"),
                    })

                st.caption("💡 Jis sticker par click karenge, wahi sticker turant print preview mein khulega.")
                render_clickable_barcode_list(clickable_items, key_prefix="storage_list")
                st.markdown("---")

                for _, row in df.iterrows():
                    item_id = row["id"]
                    item_name = row["item_name"]
                    barcode_id = row["barcode_id"]
                    price = row["price"]
                    slot_category = row["slot_category"]

                    col1, col2, col3 = st.columns([3, 1.5, 1.5])
                    with col1:
                        st.write(f"**{item_name.upper()}** (`{barcode_id}`) | Price: {price or 'N/A'} | Slot: {slot_category or 'N/A'}")
                    with col2:
                        if st.button("📥 Save History", key=f"save_app_{item_id}"):
                            record_download_history(item_name, barcode_id, st.session_state.username)
                            st.success("Saved!")
                    with col3:
                        local_img_io = generate_custom_barcode_image(item_name, barcode_id, price)
                        if st.download_button(
                            label="💾 Download PNG",
                            data=local_img_io,
                            file_name=f"{item_name}_{barcode_id}.png",
                            mime="image/png",
                            key=f"download_device_{item_id}",
                        ):
                            record_download_history(item_name, barcode_id, st.session_state.username)

        with b_tab_print:
            st.subheader("🖨️ Print 24-Sticker A4 Sheet (63.5mm × 33.9mm)")

            conn = get_db_connection()
            p_df = pd.read_sql_query("SELECT id, item_name, barcode_id, price, slot_category FROM inventory ORDER BY id DESC", conn)
            conn.close()

            if p_df.empty:
                st.info("Print karne ke liye koi products nahi hain.")
            else:
                view_mode = st.radio(
                    "View / Print Mode",
                    ["🎯 Ek Product (24-Box Sheet)", "📋 Sab Barcodes (All Products Sheet & List)"],
                    horizontal=True,
                    key="a4_24_view_mode",
                )

                with st.expander("📐 Sticker Sheet Margin Alignment (Agar print thoda upar/neeche ya left/right aaye)"):
                    c_off1, c_off2 = st.columns(2)
                    with c_off1:
                        top_off_24 = st.number_input(
                            "Top Margin (mm)",
                            min_value=0.0,
                            max_value=30.0,
                            value=12.0,
                            step=0.5,
                            key="top_off_24_mm",
                        )
                    with c_off2:
                        left_off_24 = st.number_input(
                            "Left Margin (mm)",
                            min_value=0.0,
                            max_value=30.0,
                            value=9.75,
                            step=0.5,
                            key="left_off_24_mm",
                        )

                st.markdown("---")

                all_catalog = {}
                label_to_key = {}
                for _, row in p_df.iterrows():
                    b_key = str(row["barcode_id"])
                    i_name = str(row["item_name"])
                    p_val = str(row["price"] or "")
                    img_io_item = generate_custom_barcode_image(i_name, b_key, p_val)
                    b64_item = base64.b64encode(img_io_item.getvalue()).decode("utf-8")
                    all_catalog[b_key] = {
                        "name": i_name,
                        "barcode": b_key,
                        "price": p_val,
                        "b64": b64_item,
                    }
                    label_to_key[f"{i_name.upper()} (ID: {b_key})"] = b_key

                if view_mode == "🎯 Ek Product (24-Box Sheet)":
                    selected_p_str = st.selectbox("1️⃣ Kaunsa Sticker / Product Print Karna Hai?", list(label_to_key.keys()), key="a4_24_sel_prod")
                    active_key = label_to_key[selected_p_str]
                    active_item = all_catalog[active_key]
                    p_name = active_item["name"]
                    p_barcode = active_item["barcode"]
                    p_price = active_item.get("price", "")

                    c_start, c_qty = st.columns(2)
                    with c_start:
                        start_box = st.number_input("2️⃣ Start Box # (1 to 24)", min_value=1, max_value=24, value=1, step=1)
                    max_avail = 25 - int(start_box)
                    with c_qty:
                        qty = st.number_input("3️⃣ Kitne Stickers Chahiye?", min_value=1, max_value=max_avail, value=min(6, max_avail), step=1)

                    default_boxes = list(range(int(start_box), min(25, int(start_box) + int(qty))))
                    manual_boxes_str = st.text_input(
                        "4️⃣ Ya Specific Box Numbers Likhein (Optional, comma se alag karein e.g. 7, 8, 9, 12)",
                        value=", ".join(str(x) for x in default_boxes),
                        key="a4_24_manual_boxes",
                    )

                    parsed_boxes = []
                    for part in manual_boxes_str.split(","):
                        p_clean = part.strip()
                        if p_clean.isdigit():
                            b_num = int(p_clean)
                            if 1 <= b_num <= 24 and b_num not in parsed_boxes:
                                parsed_boxes.append(b_num)

                    single_io = generate_custom_barcode_image(p_name, p_barcode, p_price)
                    box_item_map = {str(b_num): active_key for b_num in parsed_boxes}

                    slots_24 = [None] * 24
                    for b_num in parsed_boxes:
                        slots_24[b_num - 1] = active_item

                    col_dl1, col_dl2 = st.columns(2)
                    with col_dl1:
                        if st.download_button(
                            label="💾 Download Single Sticker PNG",
                            data=single_io,
                            file_name=f"{p_name}_{p_barcode}_63.5x33.9mm.png",
                            mime="image/png",
                            key="bf_dl_single_png",
                        ):
                            record_download_history(p_name, p_barcode, st.session_state.username)

                    with col_dl2:
                        printable_a4_html = build_a4_24_grid_html(
                            slots_24,
                            top_offset_mm=float(top_off_24),
                            left_offset_mm=float(left_off_24),
                            auto_print=False,
                        )
                        if st.download_button(
                            label="📄 Download 1-Page A4 Print File (.html)",
                            data=printable_a4_html.encode("utf-8"),
                            file_name=f"A4_24_Stickers_{p_name}_{p_barcode}.html",
                            mime="text/html",
                            key="bf_dl_a4_html",
                        ):
                            record_download_history(p_name, p_barcode, st.session_state.username)

                    st.markdown("#### 📋 Interactive 24-Box Sheet (Kisi bhi box `#1` se `#24` par seedha click karke sticker lagayein ya hatayein)")
                    render_interactive_24_sheet_and_print(
                        items_catalog=all_catalog,
                        box_item_map=box_item_map,
                        enabled_box_indices=parsed_boxes,
                        default_brush_key=active_key,
                        top_offset_mm=float(top_off_24),
                        left_offset_mm=float(left_off_24),
                    )

                    st.info("💡 **Zero Waste Tip:** Agar `#1` se `#6` pehle print ho chuke hain, toh **Clear Boxes** dabayein aur seedha **`#7`, `#8`, `#9`...** par click karein — `#1` se `#6` blank rahenge aur wahi half page reuse ho jayega.")

                else:
                    st.subheader("📋 Sab Saved Barcodes (All Products)")
                    search_all_bc = st.text_input("🔍 Sab Barcodes Mein Search Karein (Product Name ya Barcode ID)...", "", key="search_all_bc_mode").strip().lower()

                    filtered_df = p_df
                    if search_all_bc:
                        filtered_df = p_df[
                            p_df["item_name"].str.lower().str.contains(search_all_bc, na=False)
                            | p_df["barcode_id"].astype(str).str.lower().str.contains(search_all_bc, na=False)
                        ]

                    if filtered_df.empty:
                        st.info("Koi matching barcode nahi mila.")
                    else:
                        with st.expander("🧩 Mixed 24-Box Sheet (Alag-Alag Barcodes Ek Hi Sheet Par)", expanded=True):
                            c_fill_from, c_fill_to = st.columns(2)
                            with c_fill_from:
                                fill_start = st.number_input("Fill From Box #", min_value=1, max_value=24, value=1, step=1, key="mix_fill_start")
                            with c_fill_to:
                                fill_end = st.number_input("Fill Till Box #", min_value=int(fill_start), max_value=24, value=min(24, int(fill_start) + len(filtered_df) - 1), step=1, key="mix_fill_end")

                            filtered_keys = [str(r["barcode_id"]) for _, r in filtered_df.iterrows()]
                            mixed_map = {}
                            mixed_enabled = []

                            for idx_box in range(int(fill_start), int(fill_end) + 1):
                                item_idx = (idx_box - int(fill_start)) % len(filtered_keys)
                                chosen_k = filtered_keys[item_idx]
                                mixed_map[str(idx_box)] = chosen_k
                                mixed_enabled.append(idx_box)

                            custom_box_override = st.text_input(
                                "Specific Box Override (Optional — format `box:barcode_id`, e.g. `7:0000000000001, 8:0000000000002`)",
                                value="",
                                key="mix_box_override",
                            )
                            if custom_box_override.strip():
                                for pair in custom_box_override.split(","):
                                    if ":" in pair:
                                        b_part, k_part = pair.split(":", 1)
                                        b_s = b_part.strip()
                                        k_s = k_part.strip()
                                        if b_s.isdigit() and 1 <= int(b_s) <= 24 and k_s in all_catalog:
                                            mixed_map[b_s] = k_s
                                            if int(b_s) not in mixed_enabled:
                                                mixed_enabled.append(int(b_s))

                            slots_mixed = [None] * 24
                            for b_num in mixed_enabled:
                                k_val = mixed_map.get(str(b_num))
                                if k_val and k_val in all_catalog:
                                    slots_mixed[b_num - 1] = all_catalog[k_val]

                            mixed_html = build_a4_24_grid_html(
                                slots_mixed,
                                top_offset_mm=float(top_off_24),
                                left_offset_mm=float(left_off_24),
                                auto_print=False,
                            )
                            st.download_button(
                                label="📄 Download Mixed 1-Page A4 Print File (.html)",
                                data=mixed_html.encode("utf-8"),
                                file_name="A4_24_Mixed_Stickers.html",
                                mime="text/html",
                                key="dl_mixed_a4_html",
                            )

                            render_interactive_24_sheet_and_print(
                                items_catalog=all_catalog,
                                box_item_map=mixed_map,
                                enabled_box_indices=mixed_enabled,
                                default_brush_key=filtered_keys[0] if filtered_keys else None,
                                top_offset_mm=float(top_off_24),
                                left_offset_mm=float(left_off_24),
                            )

                        st.markdown("---")
                        st.subheader("🏷️ Sab Barcodes (Jis Sticker Par Click Karenge Wahi Print Hoga)")
                        clickable_all = []
                        for _, row in filtered_df.iterrows():
                            r_name = str(row["item_name"])
                            r_barcode = str(row["barcode_id"])
                            r_price = str(row["price"] or "")
                            r_img_io = generate_custom_barcode_image(r_name, r_barcode, r_price)
                            clickable_all.append({
                                "name": r_name,
                                "barcode": r_barcode,
                                "b64": base64.b64encode(r_img_io.getvalue()).decode("utf-8"),
                            })
                        render_clickable_barcode_list(
                            clickable_all,
                            key_prefix="all_stickers_click",
                            top_offset_mm=float(top_off_24),
                            left_offset_mm=float(left_off_24),
                        )

        with b_tab_create:
            st.subheader("➕ Naya Barcode Generate Karein")
            st.write("Item Name zaroori hai. Price aur Slot/Category optional hain. Barcode banate hi niche dikhega, aur pehle se bane naam par wahi barcode aayega.")

            with st.form("generate_barcode_form"):
                item_name = st.text_input("Item Name (Required)", placeholder="e.g. bearing 1/2 inch")

                col_p, col_s = st.columns(2)
                with col_p:
                    price_input = st.text_input("Price (Optional)", placeholder="e.g. 500")
                with col_s:
                    slot_input = st.text_input("Slot / Category (Optional)", placeholder="e.g. Rack A-3 / Hardware")

                save_btn = st.form_submit_button("Generate & Save to App")

                if save_btn:
                    clean_name = item_name.strip()
                    if clean_name:
                        conn = get_db_connection()
                        c = conn.cursor()

                        c.execute(
                            "SELECT item_name, barcode_id, price, slot_category FROM inventory WHERE LOWER(item_name) = LOWER(?)",
                            (clean_name,),
                        )
                        existing_item = c.fetchone()

                        if existing_item:
                            conn.close()
                            st.session_state.generated_preview_item = {
                                "item_name": existing_item[0],
                                "barcode_id": existing_item[1],
                                "price": existing_item[2] or "",
                                "slot_category": existing_item[3] or "",
                                "is_existing": True,
                            }
                        else:
                            auto_barcode_id = get_next_barcode_id()
                            p_clean = price_input.strip()
                            s_clean = slot_input.strip()
                            try:
                                c.execute(
                                    "INSERT INTO inventory (item_name, barcode_id, price, slot_category) VALUES (?, ?, ?, ?)",
                                    (clean_name, auto_barcode_id, p_clean, s_clean),
                                )
                                conn.commit()
                                conn.close()
                                log_activity(st.session_state.username, "CREATE", f"Created product {clean_name} with ID {auto_barcode_id}.")
                                st.session_state.generated_preview_item = {
                                    "item_name": clean_name,
                                    "barcode_id": auto_barcode_id,
                                    "price": p_clean,
                                    "slot_category": s_clean,
                                    "is_existing": False,
                                }
                            except Exception as e:
                                conn.close()
                                st.error(f"Error: {e}")
                    else:
                        st.warning("Kripya Item Name zaroor bharein.")

            if st.session_state.generated_preview_item:
                prev = st.session_state.generated_preview_item
                prev_name = prev["item_name"]
                prev_barcode = prev["barcode_id"]
                prev_price = prev["price"]
                prev_slot = prev["slot_category"]

                st.markdown("---")
                if prev["is_existing"]:
                    st.info(f"ℹ️ '{prev_name}' ka barcode pehle se bana hua hai — niche wahi barcode show ho raha hai:")
                else:
                    st.success(f"✅ '{prev_name}' ka naya barcode ban gaya hai — niche preview dekhein:")

                st.write(f"**Item:** {prev_name} | **Barcode ID:** `{prev_barcode}` | **Price:** {prev_price or 'N/A'} | **Slot/Cat:** {prev_slot or 'N/A'}")

                try:
                    gen_img_io = generate_custom_barcode_image(prev_name, prev_barcode, prev_price)
                    st.caption("💡 Sticker par click karke seedha print karein:")
                    render_clickable_barcode_list(
                        [{
                            "name": prev_name,
                            "barcode": prev_barcode,
                            "b64": base64.b64encode(gen_img_io.getvalue()).decode("utf-8"),
                        }],
                        key_prefix="gen_preview",
                    )

                    if st.download_button(
                        label="💾 Download Sticker PNG",
                        data=gen_img_io,
                        file_name=f"{prev_name}_{prev_barcode}.png",
                        mime="image/png",
                        key=f"gen_dl_{prev_barcode}",
                    ):
                        record_download_history(prev_name, prev_barcode, st.session_state.username)
                except Exception as e:
                    st.error(f"Error rendering barcode: {e}")

        with b_tab_edit:
            st.subheader("⚙️ Manage Inventory (Rename / Edit / Delete)")
            st.write("Yahan se aap kisi bhi product ka naam, price ya slot badal sakte hain, ya delete karke Trash mein bhej sakte hain.")

            conn = get_db_connection()
            c = conn.cursor()
            c.execute("SELECT id, item_name, barcode_id FROM inventory ORDER BY id DESC")
            items = c.fetchall()
            conn.close()

            if not items:
                st.info("Manage karne ke liye koi items nahi hain.")
            else:
                item_dict = {f"{item[1]} ({item[2]})": item[0] for item in items}
                selected_item_str = st.selectbox("Select Product to Modify", list(item_dict.keys()), key="bf_edit_sel")
                selected_id = item_dict[selected_item_str]

                conn = get_db_connection()
                c = conn.cursor()
                c.execute("SELECT item_name, barcode_id, price, slot_category FROM inventory WHERE id = ?", (selected_id,))
                curr_name, curr_barcode, curr_price, curr_slot = c.fetchone()
                conn.close()

                with st.form("edit_delete_form"):
                    new_name = st.text_input("Rename Product Name", value=curr_name)
                    new_price = st.text_input("Update Price", value=curr_price)
                    new_slot = st.text_input("Update Slot / Category", value=curr_slot)

                    col1, col2 = st.columns(2)
                    with col1:
                        update_btn = st.form_submit_button("💾 Save Changes")
                    with col2:
                        delete_btn = st.form_submit_button("🗑️ Move to Trash")

                    if update_btn:
                        if new_name.strip():
                            try:
                                conn = get_db_connection()
                                c = conn.cursor()
                                c.execute(
                                    "UPDATE inventory SET item_name = ?, price = ?, slot_category = ? WHERE id = ?",
                                    (new_name.strip(), new_price.strip(), new_slot.strip(), selected_id),
                                )
                                conn.commit()
                                conn.close()
                                log_activity(st.session_state.username, "UPDATE", f"Updated product details for ID {selected_id}.")
                                st.success("✅ Product details successfully updated!")
                                st.rerun()
                            except sqlite3.IntegrityError:
                                st.error("⚠️ Yeh product name pehle se exist karta hai.")
                        else:
                            st.warning("Product name khali nahi ho sakta.")

                    if delete_btn:
                        conn = get_db_connection()
                        c = conn.cursor()
                        try:
                            c.execute(
                                "INSERT INTO trash_bin (original_id, item_name, barcode_id, price, slot_category) VALUES (?, ?, ?, ?, ?)",
                                (selected_id, curr_name, curr_barcode, curr_price, curr_slot),
                            )
                            c.execute("DELETE FROM inventory WHERE id = ?", (selected_id,))
                            conn.commit()
                            conn.close()
                            log_activity(st.session_state.username, "MOVE_TO_TRASH", f"Moved product {curr_name} to trash.")
                            st.success("🗑️ Product successfully Trash folder mein bhej diya gaya hai!")
                            st.rerun()
                        except Exception as e:
                            conn.close()
                            st.error(f"Error moving to trash: {e}")

    # --- FOLDER 2: VENDOR BARCODE FOLDER (105mm x 70mm, A4-8) ---
    elif menu == "🏷️ Vendor Barcode Folder":
        st.title("🏷️ Vendor Barcode Folder (105mm × 70mm — A4-8)")
        st.write("Dusri company ke custom/vendor barcodes yahin **Save, Print, Edit aur Delete** karein — normal barcode folder se bilkul alag.")
        st.markdown("---")

        tab_create, tab_folder, tab_edit_del = st.tabs([
            "➕ Create & Save Custom Barcode",
            "📁 Saved Vendor Folder & Print",
            "✏️ Edit / Delete Saved Barcode",
        ])

        with tab_create:
            with st.form("vendor_custom_barcode_form"):
                v_barcode = st.text_input(
                    "Barcode Number (Manual Entry)",
                    placeholder="e.g. MIU801267",
                )
                c1, c2 = st.columns(2)
                with c1:
                    v_qty = st.text_input("Quantity (Optional — Bold Print)", placeholder="e.g. 1")
                    v_hsn = st.text_input("HSN Code (Optional — Bold Print)", placeholder="e.g. 8483")
                    v_company = st.text_input("Company Name (Optional — Bold Print)", placeholder="e.g. JOHN DEERE")
                with c2:
                    v_sku = st.text_input("Model / SKU / Date Code (Optional)", placeholder="e.g. 20240808PY52")
                    v_batch = st.text_input("Batch / Lot / Code (Optional)", placeholder="e.g. P0197")
                    v_net = st.text_input("Origin / Net Qty (Optional)", placeholder="e.g. JP Made in Japan")

                c3, c4 = st.columns(2)
                with c3:
                    v_mrp = st.text_input("MRP / Price Info (Optional)", placeholder="e.g. MRP Rs. 775.00 (Incl.of all taxes)")
                with c4:
                    v_serial = st.text_input("Serial / Extra Code (Optional)", placeholder="e.g. w 1801AJWH302983JX.T")

                b_col1, b_col2 = st.columns(2)
                with b_col1:
                    save_vendor_btn = st.form_submit_button("💾 Save to Vendor Folder", type="primary")
                with b_col2:
                    preview_only_btn = st.form_submit_button("👁️ Preview Only (Without Saving)")

                if save_vendor_btn or preview_only_btn:
                    clean_bc = v_barcode.strip() or get_next_barcode_id()
                    try:
                        sticker_io = generate_vendor_custom_sticker(
                            barcode_no=clean_bc,
                            sku_code=v_sku,
                            batch_code=v_batch,
                            net_qty=v_net,
                            mrp_text=v_mrp,
                            serial_code=v_serial,
                            hsn_code=v_hsn,
                            quantity_text=v_qty,
                            company_name=v_company,
                        )
                        label_title = v_company.strip() or v_sku.strip() or clean_bc
                        b64_str = base64.b64encode(sticker_io.getvalue()).decode("utf-8")

                        saved_id = None
                        if save_vendor_btn:
                            conn = get_db_connection()
                            c = conn.cursor()
                            c.execute(
                                """
                                INSERT INTO vendor_barcodes
                                (barcode_no, sku_code, batch_code, net_qty, mrp_text, serial_code,
                                 hsn_code, quantity_text, company_name, created_by, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                                """,
                                (
                                    clean_bc,
                                    v_sku.strip(),
                                    v_batch.strip(),
                                    v_net.strip(),
                                    v_mrp.strip(),
                                    v_serial.strip(),
                                    v_hsn.strip(),
                                    v_qty.strip(),
                                    v_company.strip(),
                                    st.session_state.username,
                                ),
                            )
                            saved_id = c.lastrowid
                            conn.commit()
                            conn.close()
                            log_activity(
                                st.session_state.username,
                                "SAVE_VENDOR_BARCODE",
                                f"Saved 105x70mm vendor barcode #{saved_id}: {clean_bc} ({label_title}).",
                            )
                            st.success(f"✅ Vendor Folder mein save ho gaya! (Record ID #{saved_id})")

                        st.session_state.vendor_sticker_preview = {
                            "id": saved_id,
                            "title": label_title,
                            "barcode": clean_bc,
                            "b64": b64_str,
                        }
                    except Exception as e:
                        st.error(f"Barcode generate/save karne mein error aaya: {e}")

            if st.session_state.vendor_sticker_preview:
                vp = st.session_state.vendor_sticker_preview
                st.markdown("---")
                st.subheader("🖨️ Sticker Preview (105mm × 70mm)")
                render_clickable_vendor_sticker(
                    {
                        "name": vp["title"],
                        "barcode": vp["barcode"],
                        "b64": vp["b64"],
                    },
                    key_prefix="vendor_custom_preview",
                )

                col_v_dl1, col_v_dl2 = st.columns(2)
                with col_v_dl1:
                    st.download_button(
                        label="💾 Download Sticker PNG (105×70mm)",
                        data=base64.b64decode(vp["b64"]),
                        file_name=f"vendor_105x70_{vp['barcode']}.png",
                        mime="image/png",
                        key="dl_vendor_sticker_png",
                    )
                with col_v_dl2:
                    full_8_html = build_a4_8_grid_html([vp] * 8, auto_print=False)
                    st.download_button(
                        label="📄 Download 8-Sticker A4 Print File (.html)",
                        data=full_8_html.encode("utf-8"),
                        file_name=f"A4_8_Vendor_105x70_{vp['barcode']}.html",
                        mime="text/html",
                        key="dl_vendor_a4_8_html",
                    )

        with tab_folder:
            st.subheader("📁 Saved Vendor Barcodes Folder")
            v_search = st.text_input(
                "🔍 Search Vendor Folder (Barcode No, SKU, HSN, Qty, Company, Batch, MRP, Serial)...",
                "",
                key="vendor_folder_search",
            ).strip().lower()

            with st.expander("📐 A4-8 Sheet Margin Alignment (Agar print thoda upar/neeche ya left/right aaye)"):
                cv1, cv2 = st.columns(2)
                with cv1:
                    top_off_8 = st.number_input(
                        "Top Margin (mm)",
                        min_value=0.0,
                        max_value=30.0,
                        value=8.5,
                        step=0.5,
                        key="top_off_8_mm",
                    )
                with cv2:
                    left_off_8 = st.number_input(
                        "Left Margin (mm)",
                        min_value=0.0,
                        max_value=30.0,
                        value=0.0,
                        step=0.5,
                        key="left_off_8_mm",
                    )

            conn = get_db_connection()
            v_df = pd.read_sql_query(
                """
                SELECT id, barcode_no, sku_code, batch_code, net_qty, mrp_text, serial_code,
                       hsn_code, quantity_text, company_name, created_by, updated_at
                FROM vendor_barcodes
                ORDER BY id DESC
                """,
                conn,
            )
            conn.close()

            if v_search:
                v_df = v_df[
                    v_df["barcode_no"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["sku_code"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["batch_code"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["mrp_text"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["serial_code"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["hsn_code"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["quantity_text"].astype(str).str.lower().str.contains(v_search, na=False)
                    | v_df["company_name"].astype(str).str.lower().str.contains(v_search, na=False)
                ]

            if v_df.empty:
                st.info("Vendor folder mein abhi koi saved barcode nahi hai. Pehle tab se save karein.")
            else:
                v_options = {}
                v_items_by_id = {}
                for _, r in v_df.iterrows():
                    rid = int(r["id"])
                    bc_val = str(r["barcode_no"])
                    sku_val = str(r["sku_code"] or "")
                    batch_val = str(r["batch_code"] or "")
                    net_val = str(r["net_qty"] or "")
                    mrp_val = str(r["mrp_text"] or "")
                    ser_val = str(r["serial_code"] or "")
                    hsn_val = str(r["hsn_code"] or "")
                    qty_val = str(r["quantity_text"] or "")
                    comp_val = str(r["company_name"] or "")

                    s_io = generate_vendor_custom_sticker(
                        barcode_no=bc_val,
                        sku_code=sku_val,
                        batch_code=batch_val,
                        net_qty=net_val,
                        mrp_text=mrp_val,
                        serial_code=ser_val,
                        hsn_code=hsn_val,
                        quantity_text=qty_val,
                        company_name=comp_val,
                    )
                    b64_val = base64.b64encode(s_io.getvalue()).decode("utf-8")
                    disp_title = comp_val or sku_val or bc_val
                    label_str = f"#{rid} | {disp_title} (Barcode: {bc_val})"
                    v_options[label_str] = rid
                    v_items_by_id[rid] = {
                        "id": rid,
                        "name": disp_title,
                        "barcode": bc_val,
                        "sku": sku_val,
                        "batch": batch_val,
                        "net": net_val,
                        "mrp": mrp_val,
                        "serial": ser_val,
                        "hsn": hsn_val,
                        "qty": qty_val,
                        "company": comp_val,
                        "b64": b64_val,
                    }

                sel_v_label = st.selectbox(
                    "Select Saved Vendor Barcode for A4 - 8 Sheet (105mm × 70mm)",
                    list(v_options.keys()),
                    key="vendor_folder_select",
                )
                sel_v_id = v_options[sel_v_label]
                sel_v_item = v_items_by_id[sel_v_id]

                st.write(
                    f"**Barcode:** `{sel_v_item['barcode']}` | **Company:** {sel_v_item['company'] or '-'} | "
                    f"**HSN:** {sel_v_item['hsn'] or '-'} | **Qty:** {sel_v_item['qty'] or '-'} | "
                    f"**SKU:** {sel_v_item['sku'] or '-'} | **MRP:** {sel_v_item['mrp'] or '-'}"
                )

                col_f1, col_f2 = st.columns(2)
                with col_f1:
                    st.download_button(
                        label="💾 Download PNG (105×70mm)",
                        data=base64.b64decode(sel_v_item["b64"]),
                        file_name=f"vendor_{sel_v_item['barcode']}_{sel_v_id}.png",
                        mime="image/png",
                        key=f"dl_vf_png_{sel_v_id}",
                    )
                with col_f2:
                    vf_8_html = build_a4_8_grid_html(
                        [sel_v_item] * 8,
                        top_offset_mm=float(top_off_8),
                        left_offset_mm=float(left_off_8),
                        auto_print=False,
                    )
                    st.download_button(
                        label="📄 Download 8-Sticker A4 Print File (.html)",
                        data=vf_8_html.encode("utf-8"),
                        file_name=f"A4_8_Vendor_{sel_v_item['barcode']}_{sel_v_id}.html",
                        mime="text/html",
                        key=f"dl_vf_html_{sel_v_id}",
                    )

                st.caption("Kisi bhi box (#1 to #8) par seedha click karke sticker lagayein ya hatayein, phir **Print Selected (1 Page)** dabayein.")
                render_interactive_8_sheet_and_print(
                    sticker_item=sel_v_item,
                    enabled_box_indices=[1],
                    top_offset_mm=float(top_off_8),
                    left_offset_mm=float(left_off_8),
                )

                st.markdown("---")
                st.subheader("🗂️ Sab Saved Vendor Barcodes (Click karke print karein)")
                for rid_item, it_data in v_items_by_id.items():
                    st.markdown(f"**#{rid_item} — {it_data['name']}** (`{it_data['barcode']}`)")
                    render_clickable_vendor_sticker(
                        it_data,
                        key_prefix=f"vf_card_{rid_item}",
                        top_offset_mm=float(top_off_8),
                        left_offset_mm=float(left_off_8),
                    )

        with tab_edit_del:
            st.subheader("✏️ Edit or Delete Saved Vendor Barcode")
            conn = get_db_connection()
            ed_v_df = pd.read_sql_query(
                """
                SELECT id, barcode_no, sku_code, batch_code, net_qty, mrp_text, serial_code,
                       hsn_code, quantity_text, company_name
                FROM vendor_barcodes
                ORDER BY id DESC
                """,
                conn,
            )
            conn.close()

            if ed_v_df.empty:
                st.info("Edit ya delete karne ke liye vendor folder mein koi record nahi hai.")
            else:
                ed_map = {
                    f"#{int(r['id'])} — {r['company_name'] or r['sku_code'] or r['barcode_no']} ({r['barcode_no']})": int(r["id"])
                    for _, r in ed_v_df.iterrows()
                }
                chosen_ed_label = st.selectbox(
                    "Choose Vendor Barcode to Edit or Delete",
                    list(ed_map.keys()),
                    key="vendor_edit_selector",
                )
                chosen_ed_id = ed_map[chosen_ed_label]
                curr_v = ed_v_df[ed_v_df["id"] == chosen_ed_id].iloc[0]

                with st.form(f"edit_vendor_barcode_form_{chosen_ed_id}"):
                    upd_bc = st.text_input("Barcode Number", value=str(curr_v["barcode_no"] or ""))
                    uc1, uc2 = st.columns(2)
                    with uc1:
                        upd_qty = st.text_input("Quantity (Optional — Bold Print)", value=str(curr_v["quantity_text"] or ""))
                        upd_hsn = st.text_input("HSN Code (Optional — Bold Print)", value=str(curr_v["hsn_code"] or ""))
                        upd_company = st.text_input("Company Name (Optional — Bold Print)", value=str(curr_v["company_name"] or ""))
                    with uc2:
                        upd_sku = st.text_input("Model / SKU / Date Code", value=str(curr_v["sku_code"] or ""))
                        upd_batch = st.text_input("Batch / Lot / Code", value=str(curr_v["batch_code"] or ""))
                        upd_net = st.text_input("Origin / Net Qty", value=str(curr_v["net_qty"] or ""))
                    uc3, uc4 = st.columns(2)
                    with uc3:
                        upd_mrp = st.text_input("MRP / Price Info", value=str(curr_v["mrp_text"] or ""))
                    with uc4:
                        upd_ser = st.text_input("Serial / Extra Code", value=str(curr_v["serial_code"] or ""))

                    u_btn, d_btn = st.columns(2)
                    with u_btn:
                        save_upd_v = st.form_submit_button("💾 Save Updated Barcode", type="primary")
                    with d_btn:
                        del_v = st.form_submit_button("🗑️ Delete Vendor Barcode")

                    if save_upd_v:
                        final_bc = upd_bc.strip()
                        if not final_bc:
                            st.warning("Barcode number khali nahi ho sakta.")
                        else:
                            conn = get_db_connection()
                            c = conn.cursor()
                            c.execute(
                                """
                                UPDATE vendor_barcodes
                                SET barcode_no = ?, sku_code = ?, batch_code = ?, net_qty = ?,
                                    mrp_text = ?, serial_code = ?, hsn_code = ?, quantity_text = ?,
                                    company_name = ?, updated_at = CURRENT_TIMESTAMP
                                WHERE id = ?
                                """,
                                (
                                    final_bc,
                                    upd_sku.strip(),
                                    upd_batch.strip(),
                                    upd_net.strip(),
                                    upd_mrp.strip(),
                                    upd_ser.strip(),
                                    upd_hsn.strip(),
                                    upd_qty.strip(),
                                    upd_company.strip(),
                                    chosen_ed_id,
                                ),
                            )
                            conn.commit()
                            conn.close()
                            log_activity(
                                st.session_state.username,
                                "UPDATE_VENDOR_BARCODE",
                                f"Updated vendor barcode #{chosen_ed_id} ({final_bc}).",
                            )
                            st.success("✅ Vendor barcode update ho gaya!")
                            st.rerun()

                    if del_v:
                        conn = get_db_connection()
                        c = conn.cursor()
                        c.execute("DELETE FROM vendor_barcodes WHERE id = ?", (chosen_ed_id,))
                        conn.commit()
                        conn.close()
                        log_activity(
                            st.session_state.username,
                            "DELETE_VENDOR_BARCODE",
                            f"Deleted vendor barcode #{chosen_ed_id} ({curr_v['barcode_no']}).",
                        )
                        st.success("🗑️ Vendor barcode delete ho gaya!")
                        st.rerun()

    # --- SECTION 2: APP DOWNLOADED HISTORY ---
    elif menu == "📂 App Downloaded History":
        st.title("📂 App Downloaded & Printed History")
        st.write("Yahan aap aur aapke employees dekh sakte hain ki kisne kaunsa barcode download ya print kiya hai.")
        st.markdown("---")

        conn = get_db_connection()
        history_df = pd.read_sql_query(
            "SELECT id, item_name, barcode_id, price, slot_category, downloaded_by, timestamp FROM downloaded_history ORDER BY id DESC",
            conn,
        )
        conn.close()

        if history_df.empty:
            st.info("Abhi tak app ke andar koi barcode download ya print nahi kiya gaya hai.")
        else:
            hist_csv = history_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="📥 Export Download History CSV",
                data=hist_csv,
                file_name="download_history.csv",
                mime="text/csv",
            )
            st.markdown("---")

            for _, row in history_df.iterrows():
                h_id = row["id"]
                h_name = row["item_name"]
                h_barcode = row["barcode_id"]
                h_price = row["price"]
                h_slot = row["slot_category"]
                h_user = row["downloaded_by"]
                h_time = row["timestamp"]

                with st.container():
                    st.markdown(f"### 📦 Product: **{h_name}**")
                    st.write(f"**Barcode ID:** `{h_barcode}` | **Price:** {h_price or 'N/A'} | **Slot/Cat:** {h_slot or 'N/A'}")
                    st.caption(f"Action performed by user: **{h_user}** at {h_time}")

                    try:
                        custom_io = generate_custom_barcode_image(h_name, h_barcode, h_price)
                        st.image(custom_io, width=280)
                    except Exception:
                        pass

                    st.markdown("---")

    # --- SECTION 3: TRASH / BIN FOLDER ---
    elif menu == "♻️ Trash / Bin Folder":
        st.title("♻️ Trash / Bin Folder (Deleted Items)")
        st.write("Agar koi product galti se delete ho gaya ho, toh aap use yahan se wapas **Restore** kar sakte hain.")
        st.markdown("---")

        conn = get_db_connection()
        trash_df = pd.read_sql_query("SELECT id, original_id, item_name, barcode_id, price, slot_category, deleted_at FROM trash_bin ORDER BY id DESC", conn)
        conn.close()

        if trash_df.empty:
            st.info("Trash bin bilkul khali hai.")
        else:
            for _, row in trash_df.iterrows():
                t_id = row["id"]
                orig_id = row["original_id"]
                t_name = row["item_name"]
                t_barcode = row["barcode_id"]
                t_price = row["price"]
                t_slot = row["slot_category"]
                t_time = row["deleted_at"]

                with st.container():
                    st.markdown(f"### 🗑️ Deleted Product: **{t_name}**")
                    st.write(f"**Barcode ID:** `{t_barcode}` | **Price:** {t_price or 'N/A'} | **Slot/Cat:** {t_slot or 'N/A'}")
                    st.caption(f"Deleted at: {t_time}")

                    try:
                        custom_io = generate_custom_barcode_image(t_name, t_barcode, t_price)
                        st.image(custom_io, width=280)
                    except Exception:
                        pass

                    col_r1, col_r2 = st.columns(2)
                    with col_r1:
                        if st.button("♻️ Restore Product", key=f"restore_{t_id}"):
                            try:
                                conn = get_db_connection()
                                c = conn.cursor()
                                c.execute(
                                    "INSERT INTO inventory (id, item_name, barcode_id, price, slot_category) VALUES (?, ?, ?, ?, ?)",
                                    (orig_id, t_name, t_barcode, t_price, t_slot),
                                )
                                c.execute("DELETE FROM trash_bin WHERE id = ?", (t_id,))
                                conn.commit()
                                conn.close()
                                log_activity(st.session_state.username, "RESTORE", f"Restored product {t_name} from trash.")
                                st.success(f"✅ Product '{t_name}' successfully restore ho gaya hai!")
                                st.rerun()
                            except sqlite3.IntegrityError:
                                try:
                                    c.execute(
                                        "INSERT INTO inventory (item_name, barcode_id, price, slot_category) VALUES (?, ?, ?, ?)",
                                        (t_name, t_barcode, t_price, t_slot),
                                    )
                                    c.execute("DELETE FROM trash_bin WHERE id = ?", (t_id,))
                                    conn.commit()
                                    conn.close()
                                    log_activity(st.session_state.username, "RESTORE", f"Restored product {t_name} from trash.")
                                    st.success(f"✅ Product '{t_name}' successfully restore ho gaya hai!")
                                    st.rerun()
                                except Exception as err:
                                    conn.close()
                                    st.error(f"Restore error: {err}")
                            except Exception as e:
                                st.error(f"Error: {e}")

                    with col_r2:
                        if st.button("🔥 Delete Permanently", key=f"perm_del_{t_id}"):
                            conn = get_db_connection()
                            c = conn.cursor()
                            c.execute("DELETE FROM trash_bin WHERE id = ?", (t_id,))
                            conn.commit()
                            conn.close()
                            log_activity(st.session_state.username, "PERM_DELETE", f"Permanently deleted product {t_name}.")
                            st.success("🔥 Product permanently delete ho gaya.")
                            st.rerun()

                    st.markdown("---")

    # --- SECTION 4: ACTIVITY AUDIT LOGS (Admin Only) ---
    elif menu == "📜 Activity Audit Logs" and st.session_state.role == "Admin":
        st.title("📜 Team Activity Audit Logs")
        st.write("Yahan aap dekh sakte hain ki kis user ne kab kaunsa action perform kiya hai.")
        st.markdown("---")

        conn = get_db_connection()
        logs_df = pd.read_sql_query("SELECT id, username, action_type, details, timestamp FROM activity_logs ORDER BY id DESC", conn)
        conn.close()

        if logs_df.empty:
            st.info("Abhi tak koi activity record nahi hai.")
        else:
            log_csv = logs_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="📥 Export Activity Logs CSV",
                data=log_csv,
                file_name="activity_audit_logs.csv",
                mime="text/csv",
            )
            st.markdown("---")
            st.dataframe(logs_df, use_container_width=True)

    # --- SECTION 7: MANAGE EMPLOYEE ACCESS, ADMIN PASSWORD & FORCE LOGOUT ---
    elif menu == "⚙️ Manage Employee Access" and st.session_state.role == "Admin":
        st.title("⚙️ Access Control, Password & Force Logout")
        st.write("Yahan se aap Admin ya Employee ka password badal sakte hain aur employee ko force-logout kar sakte hain.")
        st.markdown("---")

        st.subheader("🛡️ Change Admin Password")
        with st.form("change_admin_pass_form"):
            new_admin_pass = st.text_input("Naya Admin Password", type="password")
            update_admin_btn = st.form_submit_button("Update Admin Password")

            if update_admin_btn:
                if new_admin_pass.strip():
                    conn = get_db_connection()
                    c = conn.cursor()
                    c.execute(
                        "UPDATE users SET password = ? WHERE username = 'admin'",
                        (new_admin_pass.strip(),),
                    )
                    conn.commit()
                    conn.close()
                    log_activity(st.session_state.username, "CHANGE_ADMIN_PASSWORD", "Updated admin password.")
                    st.success("✅ Admin ka password badal diya gaya hai!")
                else:
                    st.warning("Naya admin password enter karein.")

        st.markdown("---")
        st.subheader("🔑 Change Employee Password")
        with st.form("change_pass_form"):
            new_emp_pass = st.text_input("Naya Employee Password", type="password")
            update_btn = st.form_submit_button("Update Employee Password")

            if update_btn:
                if new_emp_pass.strip():
                    conn = get_db_connection()
                    c = conn.cursor()
                    c.execute(
                        "UPDATE users SET password = ? WHERE username = 'employee'",
                        (new_emp_pass.strip(),),
                    )
                    conn.commit()
                    conn.close()
                    log_activity(st.session_state.username, "CHANGE_PASSWORD", "Updated employee password.")
                    st.success("✅ Employee ka password badal diya gaya hai!")
                else:
                    st.warning("Naya password enter karein.")

        st.markdown("---")
        st.subheader("🚪 Force Logout Employee")
        st.write("Agar employee login karke chhod gaya hai, toh aap yahan click karke use turant log out kar sakte hain.")

        if st.button("🚨 Force Logout Employee Now"):
            conn = get_db_connection()
            c = conn.cursor()
            c.execute("UPDATE users SET force_logout = 1 WHERE username = 'employee'")
            conn.commit()
            conn.close()
            log_activity(st.session_state.username, "FORCE_LOGOUT", "Admin force-logged out the employee.")
            st.success("✅ Employee ko successfully force logout kar diya gaya hai!")
