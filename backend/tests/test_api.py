"""API and LangGraph orchestration integration tests for Stage 3."""

import asyncio
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import httpx
import pymupdf

from app.core.config import Settings
from app.main import create_app
from app.schemas import AgentExecutionStatus, AgentName, AgentResult, ClaimState


class TestFastAPIBackend(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self._tmp_dir.name) / "uploads"
        self.settings = Settings(
            use_mock_agents=True,
            enable_supabase=False,
            max_upload_size_mb=1,
            local_upload_dir=self.upload_dir,
        )
        self.app = create_app(settings=self.settings)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def _create_sample_claim(self, claim_number: str = "SYN-API-001") -> dict:
        payload = {
            "claim_number": claim_number,
            "policy_number": "SYN-POL-5001",
            "patient_reference": "SYN-PAT-8001",
            "hospital_name": "Synthetic Care Hospital",
            "admission_date": "2026-10-01",
            "discharge_date": "2026-10-04",
            "claimed_amount": "24500.50",
            "currency": "inr",
        }
        response = self.client.post("/api/v1/claims", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_health_and_openapi_docs(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["mock_agents"])
        self.assertFalse(body["supabase_enabled"])

        docs_resp = self.client.get("/docs")
        self.assertEqual(docs_resp.status_code, 200)

    def test_claim_create_list_retrieve_and_errors(self) -> None:
        created = self._create_sample_claim("SYN-API-101")
        self.assertEqual(created["currency"], "INR")
        self.assertEqual(created["claimed_amount"], "24500.50")
        self.assertEqual(created["status"], "submitted")

        # Duplicate claim number returns 409
        dup_resp = self.client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-API-101",
                "policy_number": "SYN-POL-5001",
                "patient_reference": "SYN-PAT-8001",
            },
        )
        self.assertEqual(dup_resp.status_code, 409)
        self.assertEqual(dup_resp.json()["error_code"], "duplicate_claim_number")

        # Invalid dates return 422
        bad_resp = self.client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-API-102",
                "policy_number": "SYN-POL-5001",
                "patient_reference": "SYN-PAT-8001",
                "admission_date": "2026-10-10",
                "discharge_date": "2026-10-01",
            },
        )
        self.assertEqual(bad_resp.status_code, 422)
        self.assertEqual(bad_resp.json()["error_code"], "validation_error")

        # List & retrieve
        list_resp = self.client.get("/api/v1/claims")
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(list_resp.json()["total"], 1)

        get_resp = self.client.get(f"/api/v1/claims/{created['claim_id']}")
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.json()["claim_number"], "SYN-API-101")

        # Missing claim returns 404
        missing_resp = self.client.get(f"/api/v1/claims/{uuid4()}")
        self.assertEqual(missing_resp.status_code, 404)
        self.assertEqual(missing_resp.json()["error_code"], "claim_not_found")

    def test_document_upload_validation_and_safe_storage(self) -> None:
        created = self._create_sample_claim("SYN-API-201")
        claim_id = created["claim_id"]

        # Valid PDF with traversal characters in original filename gets sanitized
        pdf_bytes = b"%PDF-1.4\n%Synthetic test PDF\n"
        upload_resp = self.client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("../../evil name!.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(upload_resp.status_code, 201, upload_resp.text)
        upload_body = upload_resp.json()
        self.assertEqual(upload_body["storage_mode"], "local_temporary")
        self.assertIn("temporary", upload_body["persistence_notice"].lower())

        doc = upload_body["document"]
        self.assertEqual(doc["file_name"], "evil_name.pdf")
        stored_file = self.upload_dir / doc["storage_path"]
        self.assertTrue(stored_file.is_file())
        self.assertEqual(stored_file.read_bytes(), pdf_bytes)

        # List documents
        docs_list = self.client.get(f"/api/v1/claims/{claim_id}/documents")
        self.assertEqual(docs_list.status_code, 200)
        self.assertEqual(len(docs_list.json()), 1)

        # Disallowed file extension -> 415
        bad_ext = self.client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "other"},
            files={"file": ("payload.sh", b"#!/bin/sh\necho hi", "text/plain")},
        )
        self.assertEqual(bad_ext.status_code, 415)

        # Spoofed PDF signature -> 415
        spoofed_pdf = self.client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("fake.pdf", b"#!/bin/sh\nrm -rf /", "application/pdf")},
        )
        self.assertEqual(spoofed_pdf.status_code, 415)

        # Empty file -> 400
        empty_resp = self.client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        self.assertEqual(empty_resp.status_code, 400)

        # Oversized file (>1 MB limit in test settings) -> 413
        oversized_bytes = b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 64))
        big_resp = self.client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("huge.pdf", oversized_bytes, "application/pdf")},
        )
        self.assertEqual(big_resp.status_code, 413)

        # Upload for nonexistent claim -> 404
        missing_claim_upload = self.client.post(
            f"/api/v1/claims/{uuid4()}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("bill.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(missing_claim_upload.status_code, 404)

    def test_assessment_pipeline_status_and_report(self) -> None:
        created = self._create_sample_claim("SYN-API-301")
        claim_id = created["claim_id"]

        # Status before assessment
        pre_status = self.client.get(f"/api/v1/claims/{claim_id}/status")
        self.assertEqual(pre_status.status_code, 200)
        self.assertEqual(pre_status.json()["claim_status"], "submitted")
        self.assertFalse(pre_status.json()["report_available"])

        # Report before assessment -> 404
        pre_report = self.client.get(f"/api/v1/claims/{claim_id}/report")
        self.assertEqual(pre_report.status_code, 404)
        self.assertEqual(pre_report.json()["error_code"], "assessment_report_not_found")

        # Run assessment in placeholder/mock mode
        assess_resp = self.client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(assess_resp.status_code, 200, assess_resp.text)
        assess_body = assess_resp.json()

        self.assertEqual(assess_body["claim"]["status"], "pending_human_review")
        self.assertEqual(
            set(assess_body["agent_statuses"].keys()),
            {name.value for name in AgentName},
        )
        report = assess_body["report"]
        self.assertTrue(report["requires_human_review"])
        self.assertEqual(report["advisory_status"], "pending_human_review")
        self.assertEqual(report["assessment_outcome"], "completed")
        self.assertEqual(report["financial_calculation_status"], "not_calculated")
        self.assertEqual(report["findings"], [])
        self.assertIsNone(report["provisional_eligible_amount"])
        self.assertEqual(report["claimed_amount"], "24500.50")

        # Status and report after assessment
        post_status = self.client.get(f"/api/v1/claims/{claim_id}/status")
        self.assertEqual(post_status.status_code, 200)
        self.assertEqual(post_status.json()["claim_status"], "pending_human_review")
        self.assertEqual(post_status.json()["assessment_outcome"], "completed")
        self.assertEqual(
            post_status.json()["financial_calculation_status"], "not_calculated"
        )
        self.assertTrue(post_status.json()["report_available"])

        post_report = self.client.get(f"/api/v1/claims/{claim_id}/report")
        self.assertEqual(post_report.status_code, 200)
        self.assertEqual(post_report.json()["report_id"], report["report_id"])

        # Assess missing claim -> 404
        missing_assess = self.client.post(f"/api/v1/claims/{uuid4()}/assess")
        self.assertEqual(missing_assess.status_code, 404)

    def test_uploaded_document_is_processed_during_assessment(self) -> None:
        real_settings = Settings(
            local_upload_dir=Path(self._tmp_dir.name) / "real_uploads",
            use_mock_agents=False,
        )
        real_app = create_app(settings=real_settings)
        real_client = TestClient(real_app)

        created_resp = real_client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-API-DI-001",
                "policy_number": "SYN-POL-5001",
                "patient_reference": "SYN-PAT-9001",
                "hospital_name": "Synthetic Care Hospital",
                "admission_date": "2026-02-01",
                "discharge_date": "2026-02-04",
                "claimed_amount": "15000.00",
                "currency": "INR",
            },
        )
        self.assertEqual(created_resp.status_code, 201, created_resp.text)
        claim_id = created_resp.json()["claim_id"]

        # Generate a real PDF in memory.
        pdf = pymupdf.open()
        page = pdf.new_page()
        page.insert_text(
            (72, 72),
            "Synthetic Care Hospital\n"
            "Patient: SYN-PAT-8001\n"
            "Claim document for integration testing.",
        )
        pdf_bytes = pdf.tobytes()
        pdf.close()

        # Upload the PDF.
        upload_resp = real_client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "other"},
            files={
                "file": (
                    "integration_test.pdf",
                    pdf_bytes,
                    "application/pdf",
                )
            },
        )
        self.assertEqual(upload_resp.status_code, 201, upload_resp.text)

        document_id = upload_resp.json()["document"]["document_id"]

        # Run the actual assessment endpoint.
        assess_resp = real_client.post(
            f"/api/v1/claims/{claim_id}/assess"
        )
        self.assertEqual(assess_resp.status_code, 200, assess_resp.text)

        body = assess_resp.json()

        # Verify the real Document Intelligence runner executed.
        self.assertEqual(
            body["agent_statuses"]["document_intelligence"]["status"],
            "completed_with_warnings",
        )
        # Verify the real Medical Verification runner executed.
        self.assertIn("medical_verification", body["agent_statuses"])
        self.assertIn(
            body["agent_statuses"]["medical_verification"]["status"],
            ("completed", "completed_with_warnings"),
        )

        # Verify extracted document data was saved.
        final_state = real_app.state.repository.get_assessment_state(
            UUID(claim_id)
        )
        self.assertIsNotNone(final_state)

        # Verify Medical Verification results were saved.
        self.assertIsInstance(final_state["medical_verification"], dict)

        extracted = final_state["extracted_documents"]
        self.assertIn(document_id, extracted)

        document_result = extracted[document_id]
        self.assertEqual(document_result["status"], "parsed_with_warnings")
        self.assertIn(
            "Synthetic Care Hospital",
            document_result["pages"][0]["text"],
        )
        self.assertEqual(
            document_result["pages"][0]["extraction_method"],
            "pymupdf",
        )

    def test_failed_agent_is_handled_explicitly(self) -> None:
        async def failing_medical_agent(_state: ClaimState) -> dict:
            raise RuntimeError("Simulated upstream OCR timeout")

        app_with_failure = create_app(
            settings=self.settings,
            agent_runners={AgentName.MEDICAL_VERIFICATION: failing_medical_agent},
        )
        client = TestClient(app_with_failure)

        create_resp = client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-API-401",
                "policy_number": "SYN-POL-5001",
                "patient_reference": "SYN-PAT-8002",
                "claimed_amount": "12000.00",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        claim_id = create_resp.json()["claim_id"]

        assess_resp = client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(assess_resp.status_code, 200, assess_resp.text)
        body = assess_resp.json()

        self.assertEqual(body["claim"]["status"], "failed")
        self.assertEqual(
            body["agent_statuses"]["medical_verification"]["status"], "failed"
        )
        self.assertTrue(
            any("medical_verification" in err for err in body["errors"])
        )

        status_resp = client.get(f"/api/v1/claims/{claim_id}/status")
        self.assertEqual(status_resp.status_code, 200)
        self.assertEqual(status_resp.json()["claim_status"], "failed")
        self.assertEqual(
            status_resp.json()["assessment_outcome"], "partially_completed"
        )
        self.assertTrue(status_resp.json()["errors"])

    def test_duplicate_assessment_execution_and_in_progress_conflict(self) -> None:
        created = self._create_sample_claim("SYN-API-501")
        claim_id = created["claim_id"]

        first_run = self.client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(first_run.status_code, 200)
        second_run = self.client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(second_run.status_code, 200)

        # Re-running does not accumulate duplicate warnings across executions
        self.assertEqual(
            len(first_run.json()["warnings"]),
            len(second_run.json()["warnings"]),
        )

        # In-progress claim returns 409 Conflict
        claim = self.app.state.repository.get_claim(
            self.app.state.repository.list_claims()[0].claim_id
        )
        from app.schemas import ClaimStatus

        self.app.state.repository.update_claim(
            claim.model_copy(update={"status": ClaimStatus.PROCESSING})
        )
        conflict_resp = self.client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(conflict_resp.status_code, 409)
        self.assertEqual(conflict_resp.json()["error_code"], "assessment_in_progress")


class TestConcurrentAssessmentProtection(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_duplicate_assessment_requests_return_conflict(
        self,
    ) -> None:
        async def slow_doc_agent(_state: ClaimState) -> dict:
            await asyncio.sleep(0.08)
            return {
                "extracted_documents": {"mock_mode": True},
                "agent_statuses": {
                    AgentName.DOCUMENT_INTELLIGENCE: AgentResult(
                        agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Delayed mock extraction.",
                    )
                },
            }

        with tempfile.TemporaryDirectory() as tmp_dir:
            settings = Settings(
                use_mock_agents=True,
                enable_supabase=False,
                local_upload_dir=Path(tmp_dir) / "uploads",
            )
            app = create_app(
                settings=settings,
                agent_runners={AgentName.DOCUMENT_INTELLIGENCE: slow_doc_agent},
            )
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                create_resp = await client.post(
                    "/api/v1/claims",
                    json={
                        "claim_number": "SYN-CONC-001",
                        "policy_number": "SYN-POL-999",
                        "patient_reference": "SYN-PAT-999",
                    },
                )
                self.assertEqual(create_resp.status_code, 201)
                claim_id = create_resp.json()["claim_id"]

                resp_a, resp_b = await asyncio.gather(
                    client.post(f"/api/v1/claims/{claim_id}/assess"),
                    client.post(f"/api/v1/claims/{claim_id}/assess"),
                )

                codes = sorted([resp_a.status_code, resp_b.status_code])
                self.assertEqual(codes, [200, 409])
                conflict = resp_a if resp_a.status_code == 409 else resp_b
                self.assertEqual(conflict.json()["error_code"], "assessment_in_progress")


if __name__ == "__main__":
    unittest.main()
