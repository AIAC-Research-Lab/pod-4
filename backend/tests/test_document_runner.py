
"""Tests for the Document Intelligence runner."""

import asyncio
import unittest
from unittest.mock import patch
from uuid import uuid4

import pymupdf

from app.agents.document_intelligence.ocr import OcrPageResult
from app.agents.document_intelligence.runner import (
    create_document_intelligence_runner,
)
from app.database import LocalTemporaryStorage
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    Document,
    DocumentType,
)


class FakeStorage:
    """Simple storage fake for runner tests."""

    def __init__(self, documents):
        self.documents = documents

    def read_document(self, *, storage_bucket, storage_path):
        if storage_path not in self.documents:
            raise FileNotFoundError("Test document not found.")
        return self.documents[storage_path]


def create_pdf(text="Sample claim document text"):
    """Create a small PDF in memory."""
    pdf = pymupdf.open()
    page = pdf.new_page()

    if text:
        page.insert_text((72, 72), text)

    content = pdf.tobytes()
    pdf.close()
    return content


def create_document(storage_path):
    return Document(
        claim_id=uuid4(),
        document_type=DocumentType.OTHER,
        file_name=f"{storage_path}.pdf",
        storage_bucket="local-temporary",
        storage_path=storage_path,
        mime_type="application/pdf",
    )


class TestDocumentRunner(unittest.IsolatedAsyncioTestCase):

    async def test_successful_document_extraction(self):
        pdf_bytes = create_pdf()
        document = create_document("success")
        storage = FakeStorage({"success": pdf_bytes})

        runner = create_document_intelligence_runner(storage)
        result = await runner({"documents": [document]})

        self.assertIn("extracted_documents", result)
        self.assertIn(str(document.document_id), result["extracted_documents"])

        extracted = result["extracted_documents"][str(document.document_id)]

        self.assertEqual(extracted["status"], "parsed_with_warnings")
        self.assertEqual(len(extracted["pages"]), 1)
        self.assertEqual(
            extracted["pages"][0]["extraction_method"],
            "pymupdf",
        )
        self.assertIn("Sample claim document text", extracted["pages"][0]["text"])

        agent_result = result["agent_statuses"][AgentName.DOCUMENT_INTELLIGENCE]
        self.assertEqual(
            agent_result.status,
            AgentExecutionStatus.COMPLETED_WITH_WARNINGS
        )

    async def test_ocr_fallback_for_blank_pdf_page(self):
        pdf_bytes = create_pdf(text="")
        document = create_document("scanned")
        storage = FakeStorage({"scanned": pdf_bytes})

        mocked_ocr = OcrPageResult(
            page_number=1,
            text="Scanned hospital document text",
            confidence=0.92,
        )

        with patch(
            "app.agents.document_intelligence.runner.ocr_pdf_page",
            return_value=mocked_ocr,
        ) as ocr_mock:
            runner = create_document_intelligence_runner(storage)
            result = await runner({"documents": [document]})

        ocr_mock.assert_called_once()

        extracted = result["extracted_documents"][str(document.document_id)]

        self.assertEqual(extracted["pages"][0]["text"], "Scanned hospital document text")
        self.assertEqual(extracted["pages"][0]["extraction_method"], "tesseract_ocr")
        self.assertEqual(extracted["pages"][0]["confidence"], 0.92)

    async def test_storage_failure_is_reported(self):
        document = create_document("missing")
        storage = FakeStorage({})

        runner = create_document_intelligence_runner(storage)
        result = await runner({"documents": [document]})

        extracted = result["extracted_documents"][str(document.document_id)]

        self.assertEqual(extracted["status"], "failed")
        self.assertTrue(extracted["processing_errors"])

        agent_result = result["agent_statuses"][AgentName.DOCUMENT_INTELLIGENCE]
        self.assertEqual(agent_result.status,AgentExecutionStatus.FAILED)
        self.assertTrue(agent_result.errors)
        self.assertTrue(agent_result.findings)

    async def test_partial_success_when_one_document_fails(self):
        good_pdf = create_pdf()
        good_document = create_document("good")
        bad_document = create_document("bad")

        storage = FakeStorage({"good": good_pdf})

        runner = create_document_intelligence_runner(storage)
        result = await runner({"documents": [good_document, bad_document]})

        self.assertEqual(
            result["extracted_documents"][str(good_document.document_id)]["status"],
            "parsed_with_warnings",
        )
        self.assertEqual(
            result["extracted_documents"][str(bad_document.document_id)]["status"],
            "failed",
        )

        agent_result = result["agent_statuses"][AgentName.DOCUMENT_INTELLIGENCE]
        self.assertEqual(
            agent_result.status,
            AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        )
        self.assertTrue(agent_result.warnings)

    async def test_empty_document_list_returns_warning(self):
        runner = create_document_intelligence_runner(FakeStorage({}))

        result = await runner({"documents": []})

        self.assertEqual(result["extracted_documents"], {})

        agent_result = result["agent_statuses"][AgentName.DOCUMENT_INTELLIGENCE]
        self.assertEqual(
            agent_result.status,
            AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        )
        self.assertTrue(agent_result.warnings)


if __name__ == "__main__":
    unittest.main()
