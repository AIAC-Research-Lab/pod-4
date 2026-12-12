-- MediClaim AI — Initial Supabase PostgreSQL Schema
-- All data stored during development and testing must be synthetic or anonymized.
-- Note: MediClaim AI produces advisory assessment reports for human review;
-- it never autonomously approves/rejects claims or declares fraud.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Claims table
CREATE TABLE IF NOT EXISTS claims (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_number TEXT NOT NULL UNIQUE,
    policy_number TEXT NOT NULL,
    patient_reference TEXT NOT NULL, -- Synthetic/anonymized patient identifier
    hospital_name TEXT,
    admission_date DATE,
    discharge_date DATE,
    claimed_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (claimed_amount >= 0),
    currency CHAR(3) NOT NULL DEFAULT 'INR',
    status TEXT NOT NULL DEFAULT 'submitted' CHECK (
        status IN (
            'submitted',
            'processing',
            'pending_human_review',
            'human_reviewed',
            'failed'
        )
    ),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Documents table (files stored in Supabase Storage)
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    document_type TEXT NOT NULL CHECK (
        document_type IN (
            'hospital_bill',
            'discharge_summary',
            'prescription',
            'policy_document',
            'diagnostic_report',
            'other'
        )
    ),
    file_name TEXT NOT NULL,
    storage_bucket TEXT NOT NULL DEFAULT 'claim-documents',
    storage_path TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'application/pdf',
    page_count INTEGER CHECK (page_count IS NULL OR page_count >= 1),
    ocr_applied BOOLEAN NOT NULL DEFAULT FALSE,
    extracted_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_claim_id ON documents(claim_id);

-- 3. Agent execution runs table
CREATE TABLE IF NOT EXISTS agent_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    agent_name TEXT NOT NULL CHECK (
        agent_name IN (
            'document_intelligence',
            'medical_verification',
            'policy_interpretation',
            'anomaly_detection',
            'expense_assessment'
        )
    ),
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'running', 'completed', 'completed_with_warnings', 'failed', 'skipped')
    ),
    summary TEXT,
    confidence NUMERIC(4, 3) CHECK (confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)),
    output_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    errors JSONB NOT NULL DEFAULT '[]'::jsonb,
    warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_claim_id ON agent_runs(claim_id);

-- 4. Findings table (evidence-backed findings from any agent)
CREATE TABLE IF NOT EXISTS findings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    agent_run_id UUID REFERENCES agent_runs(id) ON DELETE SET NULL,
    agent_name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('info', 'low', 'medium', 'high', 'critical')),
    confidence NUMERIC(4, 3) CHECK (confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)),
    uncertainty_note TEXT,
    source_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    source_document_name TEXT NOT NULL,
    page_reference INTEGER CHECK (page_reference IS NULL OR page_reference >= 1),
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_findings_claim_id ON findings(claim_id);

-- 5. Structured assessment reports for human review
CREATE TABLE IF NOT EXISTS assessment_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL UNIQUE REFERENCES claims(id) ON DELETE CASCADE,
    claimed_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    provisional_eligible_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    requires_human_review BOOLEAN NOT NULL DEFAULT TRUE,
    executive_summary TEXT NOT NULL,
    expense_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    report_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
