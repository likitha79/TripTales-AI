"""ReportLab PDF generator for Module 8: Digital Travel Journal Export."""

from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image as PILImage
from PIL import ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from app.models.journal import JournalTheme, TravelJournalDocument

THEME_PALETTES: dict[JournalTheme, dict[str, Any]] = {
    JournalTheme.MINIMAL: {
        "primary": colors.HexColor("#111827"),
        "accent": colors.HexColor("#6B7280"),
        "muted": colors.HexColor("#4B5563"),
        "font": "Helvetica",
        "font_bold": "Helvetica-Bold",
    },
    JournalTheme.CLASSIC: {
        "primary": colors.HexColor("#1E3A5F"),
        "accent": colors.HexColor("#B45309"),
        "muted": colors.HexColor("#475569"),
        "font": "Times-Roman",
        "font_bold": "Times-Bold",
    },
    JournalTheme.ADVENTURE: {
        "primary": colors.HexColor("#065F46"),
        "accent": colors.HexColor("#D97706"),
        "muted": colors.HexColor("#374151"),
        "font": "Helvetica",
        "font_bold": "Helvetica-Bold",
    },
    JournalTheme.ELEGANT: {
        "primary": colors.HexColor("#4C1D95"),
        "accent": colors.HexColor("#9D174D"),
        "muted": colors.HexColor("#4B5563"),
        "font": "Times-Roman",
        "font_bold": "Times-Bold",
    },
}


def _load_bounded_image(
    image_path: Path | None,
    max_width_pt: float,
    max_height_pt: float,
) -> RLImage | None:
    """Load and downscale an image via Pillow to keep PDF memory usage bounded."""
    if image_path is None or not image_path.exists() or not image_path.is_file():
        return None
    try:
        with PILImage.open(image_path) as img:
            oriented = ImageOps.exif_transpose(img)
            if oriented.mode not in ("RGB", "L"):
                oriented = oriented.convert("RGB")
            oriented.thumbnail((1200, 1200), PILImage.Resampling.LANCZOS)
            orig_w, orig_h = oriented.size
            if orig_w <= 0 or orig_h <= 0:
                return None
            buf = BytesIO()
            oriented.save(buf, format="JPEG", quality=85, optimize=True)
            buf.seek(0)
    except OSError:
        return None

    scale = min(max_width_pt / orig_w, max_height_pt / orig_h, 1.0)
    draw_w = orig_w * scale
    draw_h = orig_h * scale
    return RLImage(buf, width=draw_w, height=draw_h)


def _safe_para_text(text: str) -> str:
    """Escape XML-sensitive characters and preserve line breaks for ReportLab Paragraphs."""
    return escape(text).replace("\n", "<br/>")


def render_journal_pdf(
    journal: TravelJournalDocument,
    photo_paths_by_memory_id: dict[str, Path],
) -> bytes:
    """Render a formatted, memory-bounded PDF for a digital travel journal."""
    palette = THEME_PALETTES[journal.theme]
    base_styles = getSampleStyleSheet()

    cover_title_style = ParagraphStyle(
        "JournalCoverTitle",
        parent=base_styles["Title"],
        fontName=palette["font_bold"],
        fontSize=26,
        leading=32,
        textColor=palette["primary"],
        alignment=1,
        spaceAfter=10,
    )
    subtitle_style = ParagraphStyle(
        "JournalSubtitle",
        parent=base_styles["Normal"],
        fontName=palette["font"],
        fontSize=13,
        leading=18,
        textColor=palette["accent"],
        alignment=1,
        spaceAfter=8,
    )
    chapter_heading_style = ParagraphStyle(
        "JournalChapterHeading",
        parent=base_styles["Heading2"],
        fontName=palette["font_bold"],
        fontSize=16,
        leading=22,
        textColor=palette["primary"],
        spaceBefore=6,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "JournalMeta",
        parent=base_styles["Normal"],
        fontName=palette["font"],
        fontSize=10,
        leading=14,
        textColor=palette["muted"],
        spaceAfter=8,
    )
    body_style = ParagraphStyle(
        "JournalBody",
        parent=base_styles["Normal"],
        fontName=palette["font"],
        fontSize=11,
        leading=16,
        textColor=colors.HexColor("#1F2937"),
        spaceAfter=10,
    )
    caption_style = ParagraphStyle(
        "JournalCaption",
        parent=base_styles["Italic"],
        fontName=palette["font"],
        fontSize=9.5,
        leading=13,
        textColor=palette["muted"],
        alignment=1,
        spaceBefore=4,
        spaceAfter=12,
    )

    output_buf = BytesIO()
    doc = SimpleDocTemplate(
        output_buf,
        pagesize=A4,
        leftMargin=2.0 * cm,
        rightMargin=2.0 * cm,
        topMargin=2.0 * cm,
        bottomMargin=2.0 * cm,
        title=journal.cover_title,
        author="TripTales AI",
    )

    max_img_w = A4[0] - 4.0 * cm
    story: list[Any] = []

    # Cover Page (Page 1)
    is_editorial = journal.cover_layout == "editorial"
    title_align = 0 if is_editorial else 1
    cover_title_style.alignment = title_align
    subtitle_style.alignment = title_align

    story.append(Spacer(1, 1.2 * cm))
    if journal.cover_layout == "framed":
        story.append(HRFlowable(width="100%", thickness=2.0, color=palette["primary"], spaceAfter=14))
    story.append(Paragraph(_safe_para_text(journal.cover_title), cover_title_style))
    if journal.cover_subtitle:
        story.append(Paragraph(_safe_para_text(journal.cover_subtitle), subtitle_style))
    story.append(
        Paragraph(
            _safe_para_text(
                f"{journal.destination}  •  {journal.start_date.isoformat()} to {journal.end_date.isoformat()}"
            ),
            subtitle_style,
        )
    )
    story.append(
        HRFlowable(
            width="100%" if is_editorial else "60%",
            thickness=1.5,
            color=palette["accent"],
            spaceAfter=16,
        )
    )

    if journal.cover_photo_memory_id:
        cover_img = _load_bounded_image(
            photo_paths_by_memory_id.get(journal.cover_photo_memory_id),
            max_width_pt=max_img_w,
            max_height_pt=12.0 * cm,
        )
        if cover_img is not None:
            cover_img.hAlign = "LEFT" if is_editorial else "CENTER"
            story.append(cover_img)
            story.append(Spacer(1, 0.8 * cm))

    if journal.cover_layout == "framed":
        story.append(HRFlowable(width="100%", thickness=2.0, color=palette["primary"], spaceBefore=12))

    story.append(PageBreak())

    # Page 2+: Introduction & Optional Overall Trip Story
    has_intro_page = bool(journal.introduction or journal.narrative_text)
    if journal.introduction:
        story.append(Paragraph("Introduction", chapter_heading_style))
        story.append(HRFlowable(width="100%", thickness=0.75, color=palette["accent"], spaceAfter=8))
        story.append(Paragraph(_safe_para_text(journal.introduction), body_style))
        story.append(Spacer(1, 0.5 * cm))

    # Optional overall trip narrative
    if journal.narrative_text:
        story.append(Paragraph("Trip Story", chapter_heading_style))
        story.append(HRFlowable(width="100%", thickness=0.75, color=palette["accent"], spaceAfter=8))
        story.append(Paragraph(_safe_para_text(journal.narrative_text), body_style))
        story.append(Spacer(1, 0.5 * cm))

    if has_intro_page and journal.chapters:
        story.append(PageBreak())

    # Chapters
    for idx, ch in enumerate(journal.chapters):
        if idx > 0:
            story.append(PageBreak())

        ch_title = str(ch.get("title") or f"Day {ch.get('day_number', idx + 1)}")
        story.append(Paragraph(_safe_para_text(ch_title), chapter_heading_style))

        meta_parts: list[str] = []
        if ch.get("travel_date"):
            meta_parts.append(str(ch["travel_date"]))
        locs = [str(loc) for loc in (ch.get("location_names") or []) if str(loc).strip()]
        if locs:
            meta_parts.append(", ".join(locs))
        if meta_parts:
            story.append(Paragraph(_safe_para_text("  •  ".join(meta_parts)), meta_style))

        story.append(HRFlowable(width="100%", thickness=0.5, color=palette["accent"], spaceAfter=8))

        story_text = str(ch.get("story_text") or "").strip()
        if story_text:
            story.append(Paragraph(_safe_para_text(story_text), body_style))

        for photo in ch.get("photos") or []:
            mem_id = str(photo.get("memory_id") or "")
            img_flowable = _load_bounded_image(
                photo_paths_by_memory_id.get(mem_id),
                max_width_pt=max_img_w * 0.9,
                max_height_pt=9.5 * cm,
            )
            if img_flowable is not None:
                img_flowable.hAlign = "CENTER"
                story.append(Spacer(1, 0.25 * cm))
                story.append(img_flowable)

            caption_parts: list[str] = []
            if photo.get("caption"):
                caption_parts.append(str(photo["caption"]))
            if photo.get("location_name"):
                caption_parts.append(f"Location: {photo['location_name']}")
            if photo.get("capture_date"):
                caption_parts.append(str(photo["capture_date"]))
            if caption_parts:
                story.append(Paragraph(_safe_para_text(" — ".join(caption_parts)), caption_style))

    def _draw_page_footer(canvas: Canvas, _doc: SimpleDocTemplate) -> None:
        canvas.saveState()
        canvas.setFont(palette["font"], 8.5)
        canvas.setFillColor(palette["muted"])
        canvas.drawString(2.0 * cm, 1.2 * cm, journal.cover_title[:60])
        canvas.drawRightString(A4[0] - 2.0 * cm, 1.2 * cm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onLaterPages=_draw_page_footer)
    return output_buf.getvalue()


def render_presentation_pdf(
    presentation: Any,
    photo_paths_by_memory_id: dict[str, Path],
) -> bytes:
    """Render a landscape A4 slideshow PDF from a TravelPresentationResponse."""
    from app.models.journal import JournalTheme

    try:
        theme_enum = JournalTheme(presentation.theme)
    except ValueError:
        theme_enum = JournalTheme.CLASSIC
    palette = THEME_PALETTES[theme_enum]
    base_styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "PresTitle",
        parent=base_styles["Title"],
        fontName=palette["font_bold"],
        fontSize=24,
        leading=30,
        textColor=palette["primary"],
        alignment=1,
        spaceAfter=8,
    )
    heading_style = ParagraphStyle(
        "PresHeading",
        parent=base_styles["Heading2"],
        fontName=palette["font_bold"],
        fontSize=18,
        leading=24,
        textColor=palette["primary"],
        spaceAfter=6,
    )
    sub_style = ParagraphStyle(
        "PresSub",
        parent=base_styles["Normal"],
        fontName=palette["font"],
        fontSize=12,
        leading=16,
        textColor=palette["accent"],
        alignment=1,
        spaceAfter=10,
    )
    body_style = ParagraphStyle(
        "PresBody",
        parent=base_styles["Normal"],
        fontName=palette["font"],
        fontSize=11,
        leading=15,
        textColor=colors.HexColor("#1F2937"),
        spaceAfter=8,
    )
    cap_style = ParagraphStyle(
        "PresCap",
        parent=base_styles["Italic"],
        fontName=palette["font"],
        fontSize=9.5,
        leading=13,
        textColor=palette["muted"],
        spaceAfter=10,
    )

    page_size = landscape(A4)
    output_buf = BytesIO()
    doc = SimpleDocTemplate(
        output_buf,
        pagesize=page_size,
        leftMargin=2.0 * cm,
        rightMargin=2.0 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=f"{presentation.trip_title} - Travel Presentation",
        author="TripTales AI",
    )

    max_w = page_size[0] - 4.0 * cm
    story: list[Any] = []

    for idx, slide in enumerate(presentation.slides):
        if idx > 0:
            story.append(PageBreak())

        if slide.slide_type == "title":
            story.append(Spacer(1, 3.0 * cm))
            story.append(Paragraph(_safe_para_text(slide.title), title_style))
            if slide.subtitle:
                story.append(Paragraph(_safe_para_text(slide.subtitle), sub_style))
            story.append(HRFlowable(width="50%", thickness=1.5, color=palette["accent"], spaceAfter=16))
            if presentation.poster and presentation.poster.photo_memory_id:
                hero = _load_bounded_image(
                    photo_paths_by_memory_id.get(presentation.poster.photo_memory_id),
                    max_width_pt=max_w * 0.65,
                    max_height_pt=8.0 * cm,
                )
                if hero is not None:
                    hero.hAlign = "CENTER"
                    story.append(hero)
        elif slide.slide_type == "day":
            story.append(Paragraph(_safe_para_text(slide.title), heading_style))
            if slide.locations:
                story.append(
                    Paragraph(_safe_para_text("Locations: " + ", ".join(slide.locations)), cap_style)
                )
            story.append(HRFlowable(width="100%", thickness=0.75, color=palette["accent"], spaceAfter=8))
            if slide.summary:
                story.append(Paragraph(_safe_para_text(slide.summary), body_style))
            for media in (slide.media or [])[:3]:
                img = _load_bounded_image(
                    photo_paths_by_memory_id.get(media.memory_id),
                    max_width_pt=max_w * 0.55,
                    max_height_pt=7.0 * cm,
                )
                if img is not None:
                    img.hAlign = "CENTER"
                    story.append(img)
                cap_text = media.caption or media.ai_description or media.filename or ""
                if cap_text:
                    story.append(Paragraph(_safe_para_text(cap_text), cap_style))
        else:
            story.append(Spacer(1, 1.5 * cm))
            story.append(Paragraph(_safe_para_text(slide.title), title_style))
            story.append(HRFlowable(width="50%", thickness=1.5, color=palette["accent"], spaceAfter=14))
            if slide.quotation:
                story.append(Paragraph(_safe_para_text(f'"{slide.quotation}"'), sub_style))
            for hl in (slide.highlights or [])[:4]:
                label = hl.caption or hl.filename or hl.memory_id
                story.append(Paragraph(_safe_para_text(f"• {label}"), body_style))

    doc.build(story)
    return output_buf.getvalue()
