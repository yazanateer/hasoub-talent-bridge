"""A generated sample CV (DOCX, in memory) for the Approved_Active candidate."""

import io

from docx import Document

from demo.dataset import DemoCandidate


def build_cv(candidate: DemoCandidate) -> bytes:
    document = Document()
    document.add_heading(candidate.full_name, level=0)
    document.add_paragraph(f"{candidate.title} - {candidate.location}")
    document.add_paragraph(candidate.email)
    document.add_heading("Summary", level=1)
    document.add_paragraph(
        f"{candidate.title} with {candidate.years} years of experience building web "
        "services and data pipelines."
    )
    document.add_heading("Skills", level=1)
    document.add_paragraph("Python, FastAPI, PostgreSQL, Docker, React, TypeScript")
    document.add_heading("Experience", level=1)
    document.add_paragraph(
        "Backend engineer, Example Analytics (2021-2026): designed REST APIs in Python and "
        "FastAPI, owned PostgreSQL schemas and CI pipelines."
    )
    document.add_heading("Languages", level=1)
    document.add_paragraph("Arabic, Hebrew, English")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
