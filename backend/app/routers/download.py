# -*- coding: utf-8 -*-
"""Download router — image/PDF download with audit logging.

Endpoints:
    POST /api/v1/download/image   — download a chart image (logged in)
    POST /api/v1/download/pdf     — download a PDF report (logged in)
    GET  /api/v1/admin/downloads  — admin: view download logs (paginated)
"""

import base64
import io
import os
import logging
import re
from datetime import datetime
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, get_admin_user
from app.models.auth import User
from app.models.download import DownloadLog, DL_IMAGE, DL_PDF
from app.schemas.download import ImageDownloadRequest, PDFDownloadRequest
from app.utils.exceptions import ErrorCode, raise_error
from app.utils.response import success_response

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Download"])

# Chinese font for PDF (SimHei on Windows)
_FONT_PATH = r"C:\Windows\Fonts\simhei.ttf"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _strip_data_url(data_url: str) -> bytes:
    """Convert a data URL or raw base64 string to raw bytes."""
    if "," in data_url and data_url.startswith("data:"):
        data_url = data_url.split(",", 1)[1]
    # Remove whitespace/newlines that may be present
    data_url = re.sub(r"\s+", "", data_url)
    # Add padding if needed
    missing = len(data_url) % 4
    if missing:
        data_url += "=" * (4 - missing)
    return base64.b64decode(data_url)


def _content_disposition(filename: str, fallback: str) -> str:
    """构造兼容中文文件名的 Content-Disposition。

    HTTP 响应头只能使用 latin-1 编码，直接放中文文件名会抛
    UnicodeEncodeError。这里按 RFC 5987 把 UTF-8 文件名放进 ``filename*``，
    同时提供一个 ASCII 兜底名给旧客户端。
    """
    safe_name = os.path.basename((filename or "").strip())
    safe_name = safe_name.replace("\r", "").replace("\n", "").replace('"', "")
    ascii_name = re.sub(r"[^\x20-\x7e]", "", safe_name)
    ascii_stem = ascii_name.rsplit(".", 1)[0]
    if not re.search(r"[A-Za-z0-9]", ascii_stem):
        ascii_name = fallback
    return (
        f'attachment; filename="{ascii_name}"; '
        f"filename*=UTF-8''{quote(safe_name or fallback, safe='')}"
    )


def _client_ip(request: Request) -> str:
    """客户端 IP（统一走可信代理规则，用于下载审计的 client_ip 字段）。"""
    from app.utils.net import get_client_ip

    return get_client_ip(request)


def _log_download(
    db: Session,
    user: User,
    dl_type: str,
    filename: str,
    page_source: str,
    description: str,
    file_size: int,
    client_ip: str,
) -> None:
    """Insert a download_log record."""
    rec = DownloadLog(
        uid=user.uid,
        username=user.username,
        email=user.email,
        dl_type=dl_type,
        filename=filename,
        page_source=page_source or "",
        description=description or "",
        file_size=file_size,
        client_ip=client_ip,
    )
    db.add(rec)
    db.commit()
    logger.info(
        "Download logged: uid=%s user=%s type=%s file=%s page=%s size=%d",
        user.uid, user.username, dl_type, filename, page_source, file_size,
    )


def _build_pdf(title: str, images: list, table_data: Optional[list] = None) -> bytes:
    """Generate a PDF from chart images and optional table data.

    Uses fpdf2 with SimHei font for Chinese support.
    """
    from fpdf import FPDF

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    page_w = 210.0
    margin = 10.0
    usable_w = page_w - 2 * margin

    # Register Chinese font
    font_family = "helvetica"
    if os.path.exists(_FONT_PATH):
        pdf.add_font("SimHei", "", _FONT_PATH)
        font_family = "SimHei"

    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    pdf.set_font(font_family, size=16)
    pdf.multi_cell(0, 10, title, align="C")
    pdf.ln(2)

    # Timestamp
    pdf.set_font(font_family, size=9)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(0, 5, f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", align="R")
    pdf.ln(4)
    pdf.set_text_color(0, 0, 0)

    # Images
    for idx, img_bytes in enumerate(images):
        try:
            img_io = io.BytesIO(img_bytes)
            # Determine image type
            from PIL import Image as PILImage
            pil_img = PILImage.open(img_io)
            img_w, img_h = pil_img.size
            img_io.seek(0)

            # Scale to fit page width
            ratio = usable_w / img_w if img_w > usable_w else 1.0
            # Further scale if height too large
            max_h = 180.0
            if img_h * ratio > max_h:
                ratio = max_h / img_h
            disp_w = img_w * ratio
            disp_h = img_h * ratio

            x = (page_w - disp_w) / 2
            # Ensure we're on a page with enough space
            if pdf.get_y() + disp_h > 280:
                pdf.add_page()
            y = pdf.get_y()
            pdf.image(img_io, x=x, y=y, w=disp_w, h=disp_h)
            pdf.set_y(y + disp_h + 4)
        except Exception as e:
            logger.warning("Failed to embed image %d in PDF: %s", idx, e)
            pdf.set_font(font_family, size=9)
            pdf.multi_cell(0, 5, f"[图片 {idx+1} 嵌入失败]")
            pdf.ln(2)

    # Table
    if table_data and table_data.headers:
        if pdf.get_y() > 240:
            pdf.add_page()
        pdf.ln(4)
        pdf.set_font(font_family, size=12)
        pdf.multi_cell(0, 7, "筛选结果数据", align="L")
        pdf.ln(1)

        headers = table_data.headers
        rows = table_data.rows

        # Calculate column widths
        col_count = len(headers)
        col_w = usable_w / col_count

        # Header row
        pdf.set_font(font_family, size=8)
        pdf.set_fill_color(70, 90, 120)
        pdf.set_text_color(255, 255, 255)
        for h in headers:
            pdf.cell(col_w, 7, str(h)[:30], border=1, align="C", fill=True)
        pdf.ln()

        # Data rows
        pdf.set_text_color(0, 0, 0)
        pdf.set_fill_color(245, 248, 252)
        for r_idx, row in enumerate(rows):
            if pdf.get_y() > 275:
                pdf.add_page()
                # Repeat header
                pdf.set_fill_color(70, 90, 120)
                pdf.set_text_color(255, 255, 255)
                for h in headers:
                    pdf.cell(col_w, 7, str(h)[:30], border=1, align="C", fill=True)
                pdf.ln()
                pdf.set_text_color(0, 0, 0)
                pdf.set_fill_color(245, 248, 252)
            fill = r_idx % 2 == 0
            for cell in row:
                pdf.cell(col_w, 6, str(cell)[:30], border=1, align="C", fill=fill)
            pdf.ln()

    # Footer
    pdf.set_auto_page_break(auto=False)
    page_count = pdf.pages_count
    for i in range(1, page_count + 1):
        pdf.page = i
        pdf.set_y(-12)
        pdf.set_font(font_family, size=7)
        pdf.set_text_color(150, 150, 150)
        pdf.cell(0, 5, f"第 {i} / {page_count} 页  ·  人口与经济数据分析平台", align="C")

    out = pdf.output()
    return bytes(out)


# --------------------------------------------------------------------------- #
# 1. Download chart image
# --------------------------------------------------------------------------- #
@router.post("/download/image")
async def download_image(
    body: ImageDownloadRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Download a chart image as PNG. Requires login. Logs the download."""
    img_bytes = _strip_data_url(body.image_base64)

    _log_download(
        db, current_user, DL_IMAGE, body.filename,
        body.page_source, body.description,
        len(img_bytes), _client_ip(request),
    )

    # Determine file extension
    ext = "png"
    fname = body.filename.lower()
    if fname.endswith(".jpg") or fname.endswith(".jpeg"):
        ext = "jpeg"
    elif fname.endswith(".png"):
        ext = "png"

    media_type = f"image/{ext}"
    return StreamingResponse(
        io.BytesIO(img_bytes),
        media_type=media_type,
        headers={
            "Content-Disposition": _content_disposition(body.filename, f"chart.{ext}"),
        },
    )


# --------------------------------------------------------------------------- #
# 2. Download PDF report
# --------------------------------------------------------------------------- #
@router.post("/download/pdf")
async def download_pdf(
    body: PDFDownloadRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Download a PDF report containing chart images and optional table data.

    Requires login. Logs the download.
    """
    if not body.images and not body.table:
        raise_error(ErrorCode.PARAM_ERROR)

    # Decode images
    img_bytes_list = []
    for img_b64 in body.images:
        try:
            img_bytes_list.append(_strip_data_url(img_b64))
        except Exception as e:
            logger.warning("Failed to decode image for PDF: %s", e)

    # Build PDF
    pdf_bytes = _build_pdf(
        title=body.title,
        images=img_bytes_list,
        table_data=body.table,
    )

    _log_download(
        db, current_user, DL_PDF, body.filename,
        body.page_source, body.description,
        len(pdf_bytes), _client_ip(request),
    )

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": _content_disposition(body.filename, "report.pdf"),
        },
    )


# --------------------------------------------------------------------------- #
# 3. Admin: view download logs
# --------------------------------------------------------------------------- #
@router.get("/admin/downloads")
async def list_downloads(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    dl_type: str = Query("", description="Filter by download type: image/pdf"),
    uid: int = Query(0, description="Filter by user UID"),
    page_source: str = Query("", description="Filter by page source keyword"),
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only: query download logs with pagination and filters."""
    query = db.query(DownloadLog)

    if dl_type:
        query = query.filter(DownloadLog.dl_type == dl_type)
    if uid:
        query = query.filter(DownloadLog.uid == uid)
    if page_source:
        query = query.filter(DownloadLog.page_source.like(f"%{page_source}%"))

    total = query.count()
    logs = (
        query.order_by(DownloadLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return success_response(data={
        "total": total,
        "page": page,
        "page_size": page_size,
        "logs": [
            {
                "id": log.id,
                "uid": log.uid,
                "username": log.username,
                "email": log.email,
                "dl_type": log.dl_type,
                "filename": log.filename,
                "page_source": log.page_source,
                "description": log.description,
                "file_size": log.file_size,
                "client_ip": log.client_ip,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ],
    })


# --------------------------------------------------------------------------- #
# 4. Admin: download statistics summary
# --------------------------------------------------------------------------- #
@router.get("/admin/downloads/stats")
async def download_stats(
    request: Request,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only: get summary statistics of downloads."""
    from sqlalchemy import func

    total = db.query(func.count(DownloadLog.id)).scalar() or 0
    image_count = db.query(func.count(DownloadLog.id)).filter(
        DownloadLog.dl_type == DL_IMAGE
    ).scalar() or 0
    pdf_count = db.query(func.count(DownloadLog.id)).filter(
        DownloadLog.dl_type == DL_PDF
    ).scalar() or 0
    total_size = db.query(func.sum(DownloadLog.file_size)).scalar() or 0
    user_count = db.query(func.count(func.distinct(DownloadLog.uid))).scalar() or 0

    return success_response(data={
        "total_downloads": total,
        "image_downloads": image_count,
        "pdf_downloads": pdf_count,
        "total_size_bytes": total_size,
        "unique_users": user_count,
    })
