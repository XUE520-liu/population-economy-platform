# -*- coding: utf-8 -*-
"""Pydantic schemas for download-related request bodies."""

from typing import Optional, List

from pydantic import BaseModel, field_validator


class ImageDownloadRequest(BaseModel):
    """Request body for chart image download."""
    image_base64: str = ""
    filename: str = "chart.png"
    page_source: str = ""
    description: str = ""

    @field_validator("image_base64")
    @classmethod
    def must_have_image(cls, v):
        if not v or len(v) < 100:
            raise ValueError("图片数据不能为空")
        return v

    @field_validator("filename")
    @classmethod
    def sanitize_filename(cls, v):
        if not v:
            return "chart.png"
        # Strip path separators
        return v.replace("/", "_").replace("\\", "_").replace("..", "")


class TableData(BaseModel):
    """A simple table to embed in the PDF."""
    headers: List[str] = []
    rows: List[List[str]] = []


class PDFDownloadRequest(BaseModel):
    """Request body for PDF report download.

    The PDF can contain one or more chart images plus an optional
    filtered data table.
    """
    title: str = "数据报告"
    page_source: str = ""
    description: str = ""
    filename: str = "report.pdf"
    # List of base64-encoded PNG images (data URL or raw base64)
    images: List[str] = []
    # Optional table data (filtered results)
    table: Optional[TableData] = None

    @field_validator("filename")
    @classmethod
    def sanitize_filename(cls, v):
        if not v:
            return "report.pdf"
        if not v.lower().endswith(".pdf"):
            v += ".pdf"
        return v.replace("/", "_").replace("\\", "_").replace("..", "")
