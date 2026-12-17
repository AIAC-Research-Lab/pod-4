-- MediClaim AI — Supabase PostgreSQL Schema, Storage Setup, and Access Policies
-- Owner: Member 5 (Database, Anomaly Detection and Expense Assessment)
--
-- Guardrails:
-- 1. All data stored during development and testing must be synthetic or anonymized.
-- 2. MediClaim AI produces advisory assessment reports for human review only;
--    it never autonomously approves/rejects claims or declares fraud.
-- 3. provisional_eligible_amount MUST remain NULL unless financial_calculation_status = 'calculated'.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Shared trigger function to keep updated_at synchronized on row updates
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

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
    currency CHAR(3) NOT NULL DEFAULT 'INR' CHECK (currency ~ '^[A-Z]{3}$'),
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
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_claims_stay_dates CHECK (
        discharge_date IS NULL
        OR admission_date IS NULL
        OR discharge_date >= admission_date
    )
);

CREATE INDEX IF NOT EXISTS idx_claims_status ON claims(status);
CREATE INDEX IF NOT EXISTS idx_claims_created_at ON claims(created_at DESC);

DROP TRIGGER IF EXISTS trg_claims_updated_at ON claims;
CREATE TRIGGER trg_claims_updated_at
    BEFORE UPDATE ON claims
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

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
    file_hash TEXT, -- SHA-256 hex digest for duplicate document detection
    size_bytes BIGINT CHECK (size_bytes IS NULL OR size_bytes >= 0),
    page_count INTEGER CHECK (page_count IS NULL OR page_count >= 1),
    ocr_applied BOOLEAN NOT NULL DEFAULT FALSE,
    extracted_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Safe idempotent migration for pre-existing documents table
ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_hash TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS size_bytes BIGINT;

CREATE INDEX IF NOT EXISTS idx_documents_claim_id ON documents(claim_id);
CREATE INDEX IF NOT EXISTS idx_documents_claim_hash
    ON documents(claim_id, file_hash)
    WHERE file_hash IS NOT NULL;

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
CREATE INDEX IF NOT EXISTS idx_agent_runs_claim_agent_created
    ON agent_runs(claim_id, agent_name, created_at DESC);

-- 4. Findings table (evidence-backed findings from any agent)
CREATE TABLE IF NOT EXISTS findings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    agent_run_id UUID REFERENCES agent_runs(id) ON DELETE SET NULL,
    agent_name TEXT NOT NULL CHECK (
        agent_name IN (
            'document_intelligence',
            'medical_verification',
            'policy_interpretation',
            'anomaly_detection',
            'expense_assessment'
        )
    ),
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
CREATE INDEX IF NOT EXISTS idx_findings_agent_run_id ON findings(agent_run_id);

-- 5. Structured assessment reports for human review
CREATE TABLE IF NOT EXISTS assessment_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_id UUID NOT NULL DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL UNIQUE REFERENCES claims(id) ON DELETE CASCADE,
    claim_number TEXT NOT NULL DEFAULT '',
    requires_human_review BOOLEAN NOT NULL DEFAULT TRUE CHECK (requires_human_review = TRUE),
    advisory_status TEXT NOT NULL DEFAULT 'pending_human_review' CHECK (
        advisory_status = 'pending_human_review'
    ),
    assessment_outcome TEXT NOT NULL DEFAULT 'completed' CHECK (
        assessment_outcome IN ('completed', 'partially_completed', 'failed')
    ),
    financial_calculation_status TEXT NOT NULL DEFAULT 'not_calculated' CHECK (
        financial_calculation_status IN ('calculated', 'not_calculated', 'failed')
    ),
    claimed_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (claimed_amount >= 0),
    provisional_eligible_amount NUMERIC(12, 2) CHECK (
        provisional_eligible_amount IS NULL OR provisional_eligible_amount >= 0
    ),
    currency CHAR(3) NOT NULL DEFAULT 'INR' CHECK (currency ~ '^[A-Z]{3}$'),
    executive_summary TEXT NOT NULL,
    expense_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    unresolved_items JSONB NOT NULL DEFAULT '[]'::jsonb,
    warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
    errors JSONB NOT NULL DEFAULT '[]'::jsonb,
    report_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    state_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_assessment_report_financial_consistency CHECK (
        (financial_calculation_status = 'calculated' AND provisional_eligible_amount IS NOT NULL)
        OR (financial_calculation_status <> 'calculated' AND provisional_eligible_amount IS NULL)
    )
);

-- Safe idempotent migration for pre-existing assessment_reports table
ALTER TABLE assessment_reports
    ALTER COLUMN provisional_eligible_amount DROP NOT NULL,
    ALTER COLUMN provisional_eligible_amount DROP DEFAULT;
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS report_id UUID NOT NULL DEFAULT gen_random_uuid();
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS claim_number TEXT NOT NULL DEFAULT '';
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS advisory_status TEXT NOT NULL DEFAULT 'pending_human_review';
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS assessment_outcome TEXT NOT NULL DEFAULT 'completed';
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS financial_calculation_status TEXT NOT NULL DEFAULT 'not_calculated';
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS currency CHAR(3) NOT NULL DEFAULT 'INR';
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS unresolved_items JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS warnings JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS errors JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE assessment_reports ADD COLUMN IF NOT EXISTS state_payload JSONB NOT NULL DEFAULT '{}'::jsonb;

DROP TRIGGER IF EXISTS trg_assessment_reports_updated_at ON assessment_reports;
CREATE TRIGGER trg_assessment_reports_updated_at
    BEFORE UPDATE ON assessment_reports
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- 6. Row-Level Security (RLS) access policies
-- Backend API uses Supabase service_role key (never exposed to frontend).
-- Authenticated examiners get controlled access; anonymous public access is denied.
ALTER TABLE claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE findings ENABLE ROW LEVEL SECURITY;
ALTER TABLE assessment_reports ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'claims',
        'documents',
        'agent_runs',
        'findings',
        'assessment_reports'
    ]
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE format(
                'DROP POLICY IF EXISTS service_role_full_access ON %I; '
                'CREATE POLICY service_role_full_access ON %I FOR ALL TO service_role USING (true) WITH CHECK (true);',
                tbl, tbl
            );
        END IF;

        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE format(
                'DROP POLICY IF EXISTS authenticated_read_access ON %I; '
                'CREATE POLICY authenticated_read_access ON %I FOR SELECT TO authenticated USING (true);',
                tbl, tbl
            );
        END IF;
    END LOOP;

    -- Authenticated examiners may create/update claims and upload document metadata
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        DROP POLICY IF EXISTS authenticated_insert_claims ON claims;
        CREATE POLICY authenticated_insert_claims
            ON claims FOR INSERT TO authenticated WITH CHECK (true);

        DROP POLICY IF EXISTS authenticated_update_claims ON claims;
        CREATE POLICY authenticated_update_claims
            ON claims FOR UPDATE TO authenticated USING (true) WITH CHECK (true);

        DROP POLICY IF EXISTS authenticated_insert_documents ON documents;
        CREATE POLICY authenticated_insert_documents
            ON documents FOR INSERT TO authenticated WITH CHECK (true);
    END IF;
END $$;

-- 7. Supabase Storage bucket & access policies (guarded for Supabase environments)
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'storage' AND table_name = 'buckets'
    ) THEN
        INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
        VALUES (
            'claim-documents',
            'claim-documents',
            FALSE,
            26214400, -- 25 MiB (matches MAX_UPLOAD_SIZE_MB=25)
            ARRAY['application/pdf', 'image/png', 'image/jpeg']
        )
        ON CONFLICT (id) DO UPDATE
        SET
            public = EXCLUDED.public,
            file_size_limit = EXCLUDED.file_size_limit,
            allowed_mime_types = EXCLUDED.allowed_mime_types;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'storage' AND table_name = 'objects'
    ) THEN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            DROP POLICY IF EXISTS claim_docs_service_role_all ON storage.objects;
            CREATE POLICY claim_docs_service_role_all
                ON storage.objects FOR ALL TO service_role
                USING (bucket_id = 'claim-documents')
                WITH CHECK (bucket_id = 'claim-documents');
        END IF;

        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            DROP POLICY IF EXISTS claim_docs_authenticated_read ON storage.objects;
            CREATE POLICY claim_docs_authenticated_read
                ON storage.objects FOR SELECT TO authenticated
                USING (bucket_id = 'claim-documents');

            DROP POLICY IF EXISTS claim_docs_authenticated_insert ON storage.objects;
            CREATE POLICY claim_docs_authenticated_insert
                ON storage.objects FOR INSERT TO authenticated
                WITH CHECK (bucket_id = 'claim-documents');
        END IF;
    END IF;
END $$;
