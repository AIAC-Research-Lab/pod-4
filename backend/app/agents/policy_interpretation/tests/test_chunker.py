"""Unit tests for Document Intelligence adapter and policy chunker."""

import unittest
from uuid import uuid4

from app.agents.policy_interpretation.chunker import (
    adapt_extracted_documents,
    chunk_policy_documents,
)
from app.schemas.claim import Document
from app.schemas.enums import DocumentType


class TestPolicyChunker(unittest.TestCase):
    def test_adapts_document_intelligence_to_state_dict_and_deduplicates_pages(
        self,
    ) -> None:
        policy_id = uuid4()
        bill_id = uuid4()
        extracted_documents = {
            str(bill_id): {
                "document_id": str(bill_id),
                "file_name": "synthetic_bill.pdf",
                "document_type": "hospital_bill",
                "status": "parsed",
                "pages": [{"page_number": 1, "text": "Room charges INR 5000"}],
            },
            str(policy_id): {
                "document_id": str(policy_id),
                "file_name": "synthetic_policy.pdf",
                "document_type": "policy_document",
                "status": "parsed_with_warnings",
                "policy_clauses": [
                    {
                        "clause_type": "room_rent_limit",
                        "section_title": {
                            "value": "Section 4.1: Room Rent",
                            "raw_text": "Section 4.1: Room Rent",
                            "status": "extracted",
                            "evidence": [
                                {
                                    "document_id": str(policy_id),
                                    "document_name": "synthetic_policy.pdf",
                                    "page_number": 2,
                                    "section": "Policy Section Heading",
                                    "quote": "Section 4.1: Room Rent",
                                }
                            ],
                            "provenance": {
                                "extraction_method": "tesseract_ocr",
                                "ocr_confidence": 0.88,
                            },
                        },
                        "clause_text": "Room rent is capped at INR 5,000 per day.",
                        "numeric_values_raw": ["INR 5,000"],
                        "evidence": {
                            "document_id": str(policy_id),
                            "document_name": "synthetic_policy.pdf",
                            "page_number": 2,
                            "section": "Section 4.1: Room Rent",
                            "quote": "Room rent is capped at INR 5,000 per day.",
                        },
                        "provenance": {
                            "extraction_method": "tesseract_ocr",
                            "ocr_confidence": 0.88,
                        },
                    }
                ],
                "pages": [
                    {
                        "page_number": 1,
                        "text": (
                            "Section 1.1: Inpatient Coverage\n"
                            "Medically necessary inpatient hospitalisation is covered."
                        ),
                        "extraction_method": "pymupdf",
                        "confidence": None,
                    },
                    {
                        "page_number": 2,
                        "text": (
                            "Section 4.1: Room Rent\n"
                            "Room rent is capped at INR 5,000 per day."
                        ),
                        "extraction_method": "tesseract_ocr",
                        "confidence": 0.88,
                    },
                ],
                "warnings": ["Minor OCR blur on page 2."],
            },
        }

        collection = adapt_extracted_documents(extracted_documents)
        self.assertFalse(collection.missing_policy_document)
        self.assertEqual(collection.unreadable_policy_documents, [])
        self.assertEqual(len(collection.policy_documents), 1)

        chunks = chunk_policy_documents(collection)
        # 1 pre-extracted clause on page 2 + 1 coverage section from page 1 (page 2 not duplicated)
        self.assertEqual(len(chunks), 2)

        clause_chunk = chunks[0]
        self.assertEqual(clause_chunk.clause_type_hint, "room_rent_limit")
        self.assertEqual(clause_chunk.section_title, "Section 4.1: Room Rent")
        self.assertEqual(clause_chunk.page_number, 2)
        self.assertEqual(clause_chunk.ocr_confidence, 0.88)
        self.assertEqual(clause_chunk.numeric_mentions, ["INR 5,000"])
        assert clause_chunk.evidence is not None
        self.assertEqual(clause_chunk.evidence.document_id, policy_id)

        coverage_chunk = chunks[1]
        self.assertEqual(coverage_chunk.page_number, 1)
        self.assertEqual(coverage_chunk.section_title, "Section 1.1: Inpatient Coverage")
        self.assertIn("inpatient hospitalisation", coverage_chunk.text)

    def test_simple_page_and_text_fallback_formats(self) -> None:
        # Pages-only fallback
        pages_only = {
            "policy-doc": {
                "file_name": "fallback_policy.pdf",
                "document_type": "policy_document",
                "pages": [
                    {
                        "page_number": 1,
                        "text": "Section 2.1: Co-payment\n10% co-payment applies.",
                    }
                ],
            }
        }
        chunks_a = chunk_policy_documents(adapt_extracted_documents(pages_only))
        self.assertEqual(len(chunks_a), 1)
        self.assertEqual(chunks_a[0].section_title, "Section 2.1: Co-payment")
        self.assertEqual(chunks_a[0].numeric_mentions, ["10%"])

        # Top-level flat text fallback
        flat_text = {
            "file_name": "flat_policy.pdf",
            "document_type": "policy_document",
            "text": "Waiting period of 30 days applies from policy inception.",
        }
        chunks_b = chunk_policy_documents(adapt_extracted_documents(flat_text))
        self.assertEqual(len(chunks_b), 1)
        self.assertEqual(chunks_b[0].page_number, 1)
        self.assertEqual(chunks_b[0].numeric_mentions, ["30 days"])

    def test_invalid_inputs_and_malformed_entries(self) -> None:
        # Malformed extracted_documents type
        empty_col = adapt_extracted_documents(None)
        self.assertTrue(empty_col.missing_policy_document)
        self.assertEqual(chunk_policy_documents(empty_col), [])

        # Malformed entry inside extracted_documents alongside valid policy
        malformed_col = adapt_extracted_documents(
            {
                "bad-entry": "not-a-dict",
                "pol-1": {
                    "document_type": "policy_document",
                    "file_name": "ok.pdf",
                    "text": "Deductible INR 1000 per claim.",
                },
            }
        )
        self.assertTrue(any("malformed" in w.lower() for w in malformed_col.warnings))
        self.assertEqual(len(chunk_policy_documents(malformed_col)), 1)

        with self.assertRaises(ValueError):
            chunk_policy_documents(malformed_col, max_chunk_chars=50)

    def test_edge_cases_missing_unreadable_failed_and_long_chunk_splitting(
        self,
    ) -> None:
        claim_id = uuid4()
        registered_policy = Document(
            claim_id=claim_id,
            document_type=DocumentType.POLICY_DOCUMENT,
            file_name="registered_policy.pdf",
            storage_path=f"{claim_id}/registered_policy.pdf",
        )

        # Missing policy document when only bill is extracted
        missing_col = adapt_extracted_documents(
            {
                "bill-1": {
                    "document_type": "hospital_bill",
                    "file_name": "bill.pdf",
                    "text": "Total 5000",
                }
            },
            documents=[registered_policy],
        )
        self.assertTrue(missing_col.missing_policy_document)
        self.assertEqual(chunk_policy_documents(missing_col), [])

        # Unreadable and failed policy documents must not emit chunks
        unreadable_col = adapt_extracted_documents(
            {
                "pol-unreadable": {
                    "document_type": "policy_document",
                    "file_name": "scan.pdf",
                    "status": "unreadable",
                    "pages": [],
                },
                "pol-failed": {
                    "document_type": "policy_document",
                    "file_name": "corrupt.pdf",
                    "status": "failed",
                    "processing_errors": ["Corrupt PDF header"],
                },
            }
        )
        self.assertFalse(unreadable_col.missing_policy_document)
        self.assertEqual(
            unreadable_col.unreadable_policy_documents, ["scan.pdf", "corrupt.pdf"]
        )
        self.assertEqual(chunk_policy_documents(unreadable_col), [])

        # Long paragraph splitting preserves page number and section title
        long_text = " ".join(
            [f"Sentence {i} describes standard exclusion wording." for i in range(1, 20)]
        )
        long_col = adapt_extracted_documents(
            {
                "pol-long": {
                    "document_type": "policy_document",
                    "file_name": "long_policy.pdf",
                    "pages": [
                        {
                            "page_number": 4,
                            "text": f"Section 6.1: Exclusions\n{long_text}",
                        }
                    ],
                }
            }
        )
        split_chunks = chunk_policy_documents(long_col, max_chunk_chars=200)
        self.assertGreater(len(split_chunks), 1)
        for chunk in split_chunks:
            self.assertLessEqual(len(chunk.text), 200)
            self.assertEqual(chunk.page_number, 4)
            self.assertEqual(chunk.section_title, "Section 6.1: Exclusions")
