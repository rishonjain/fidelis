CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS users (
  id serial PRIMARY KEY,
  email text UNIQUE NOT NULL,
  pw_hash text NOT NULL,
  role text NOT NULL CHECK (role IN ('officer', 'admin')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
  token text PRIMARY KEY,
  user_id int NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS cases (
  id serial PRIMARY KEY,
  applicant_name text NOT NULL,
  declared_employer text,
  proposed_emi numeric NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('uploading', 'queued', 'processing', 'ready', 'failed', 'decided')),
  result jsonb,
  overrides jsonb NOT NULL DEFAULT '{}',
  decision text CHECK (decision IN ('approve', 'reject', 'refer')),
  decision_reason text,
  error text,
  created_by int REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  purged_at timestamptz
);
CREATE INDEX IF NOT EXISTS cases_status ON cases (status, id);

CREATE TABLE IF NOT EXISTS documents (
  id serial PRIMARY KEY,
  case_id int NOT NULL REFERENCES cases ON DELETE CASCADE,
  filename text NOT NULL,
  path text NOT NULL,
  doc_type text,
  pages int
);

CREATE TABLE IF NOT EXISTS transactions (
  id bigserial PRIMARY KEY,
  case_id int NOT NULL REFERENCES cases ON DELETE CASCADE,
  doc_id int NOT NULL,
  idx int NOT NULL,
  date date NOT NULL,
  narration text NOT NULL,
  debit numeric NOT NULL,
  credit numeric NOT NULL,
  balance numeric NOT NULL,
  page int NOT NULL,
  category text NOT NULL,
  category_source text NOT NULL
);
CREATE INDEX IF NOT EXISTS transactions_case ON transactions (case_id, doc_id, idx);

CREATE TABLE IF NOT EXISTS step_runs (
  id bigserial PRIMARY KEY,
  case_id int NOT NULL,
  step text NOT NULL,
  ms int NOT NULL,
  tokens_in int NOT NULL DEFAULT 0,
  tokens_out int NOT NULL DEFAULT 0,
  calls int NOT NULL DEFAULT 0,
  ok boolean NOT NULL,
  error text,
  at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit (
  id bigserial PRIMARY KEY,
  case_id int,
  user_id int,
  action text NOT NULL,
  detail jsonb NOT NULL DEFAULT '{}',
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_case ON audit (case_id, at);

CREATE TABLE IF NOT EXISTS policy (
  id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  rules jsonb NOT NULL,
  text text NOT NULL DEFAULT '',
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS policy_chunks (
  id serial PRIMARY KEY,
  text text NOT NULL,
  embedding vector
);

-- how the applicant earns: salaried, self_employed, or null to read it from the statement
ALTER TABLE cases ADD COLUMN IF NOT EXISTS income_type text CHECK (income_type IN ('salaried', 'self_employed'));

-- The PDF itself, so a host whose disk is wiped on restart (Render's free plan) can rewrite the file.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS content bytea;
