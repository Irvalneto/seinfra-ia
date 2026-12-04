CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE OR REPLACE FUNCTION f_unaccent(text) RETURNS text
  LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
  AS $$ SELECT public.unaccent('public.unaccent', $1) $$;

-- Sem acento e com plurais "ões"/"ãos"/"ães" levados ao singular ANTES do radical: sem isso
-- "licitações" (licitaco) e "licitação" (licitaca) não casam depois de tirar o acento.
CREATE OR REPLACE FUNCTION f_normalizar(text) RETURNS text
  LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
  AS $$ SELECT regexp_replace(lower(public.f_unaccent($1)), '(oes|aos|aes)\M', 'ao', 'g') $$;

CREATE TABLE IF NOT EXISTS normas (
  id text PRIMARY KEY,
  titulo text NOT NULL,
  tipo text NOT NULL,
  numero text NOT NULL,
  ano int NOT NULL,
  orgao text NOT NULL,
  ementa text NOT NULL,
  situacao text NOT NULL,
  nota_vigencia text NOT NULL DEFAULT '',
  fonte_url text NOT NULL,
  sha256 text NOT NULL,
  apelidos text[] NOT NULL DEFAULT '{}',
  indexado_em timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dispositivos (
  id bigserial PRIMARY KEY,
  norma_id text NOT NULL REFERENCES normas(id) ON DELETE CASCADE,
  ordem int NOT NULL,
  rotulo text NOT NULL,
  artigo text,
  parte int NOT NULL DEFAULT 1,
  hierarquia text[] NOT NULL DEFAULT '{}',
  texto text NOT NULL,
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('portuguese', f_normalizar(rotulo || ' ' || texto))) STORED,
  embedding vector(768)
);

CREATE INDEX IF NOT EXISTS dispositivos_tsv ON dispositivos USING gin(tsv);
CREATE INDEX IF NOT EXISTS dispositivos_emb ON dispositivos USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS dispositivos_norma_art ON dispositivos(norma_id, artigo);

-- Migração: bancos criados antes de f_normalizar têm tsv com f_unaccent; recria a coluna.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_attribute a JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
    WHERE a.attrelid = 'dispositivos'::regclass AND a.attname = 'tsv'
      AND pg_get_expr(d.adbin, d.adrelid) LIKE '%f_normalizar%'
  ) THEN
    ALTER TABLE dispositivos DROP COLUMN IF EXISTS tsv;
    ALTER TABLE dispositivos ADD COLUMN tsv tsvector
      GENERATED ALWAYS AS (to_tsvector('portuguese', f_normalizar(rotulo || ' ' || texto))) STORED;
    CREATE INDEX IF NOT EXISTS dispositivos_tsv ON dispositivos USING gin(tsv);
  END IF;
END $$;
