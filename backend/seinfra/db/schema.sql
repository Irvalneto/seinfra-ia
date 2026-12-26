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
DO $$
BEGIN
  IF (SELECT atttypmod FROM pg_attribute WHERE attrelid = 'dispositivos'::regclass AND attname = 'embedding') <= 2000 THEN
    CREATE INDEX IF NOT EXISTS dispositivos_emb ON dispositivos USING hnsw (embedding vector_cosine_ops);
  END IF;
END $$;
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

-- ===== Aplicação (Plano 2) =====
CREATE TABLE IF NOT EXISTS usuarios (
  id bigserial PRIMARY KEY, email text UNIQUE NOT NULL, nome text NOT NULL, senha_hash text NOT NULL,
  admin bool NOT NULL DEFAULT false, criado_em timestamptz NOT NULL DEFAULT now());
-- Migração (Plano 7): contas desativáveis e contas novas sem papel de admin. Antes daqui todo usuário nascia
-- com admin = true sem que isso valesse nada; na primeira atualização só o primeiro usuário (o da instalação)
-- continua administrador. Roda uma vez só: depois a coluna `ativo` existe e o bloco não faz nada.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_schema = current_schema() AND table_name = 'usuarios' AND column_name = 'ativo') THEN
    ALTER TABLE usuarios ADD COLUMN ativo bool NOT NULL DEFAULT true;
    ALTER TABLE usuarios ALTER COLUMN admin SET DEFAULT false;
    UPDATE usuarios SET admin = (id = (SELECT min(id) FROM usuarios));
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS sessoes (
  token_hash text PRIMARY KEY, usuario_id bigint NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  expira_em timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS tentativas_login (
  id bigserial PRIMARY KEY, email text NOT NULL, quando timestamptz NOT NULL DEFAULT now(), sucesso bool NOT NULL);
CREATE INDEX IF NOT EXISTS tentativas_login_email_quando ON tentativas_login(email, quando);
CREATE TABLE IF NOT EXISTS conversas (
  id bigserial PRIMARY KEY, usuario_id bigint NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  titulo text NOT NULL, criada_em timestamptz NOT NULL DEFAULT now(), atualizada_em timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS mensagens (
  id bigserial PRIMARY KEY, conversa_id bigint NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
  papel text NOT NULL CHECK (papel IN ('usuario', 'assistente')), conteudo text NOT NULL,
  citacoes jsonb NOT NULL DEFAULT '[]', avisos jsonb NOT NULL DEFAULT '[]', modo text,
  criada_em timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS auditoria (
  id bigserial PRIMARY KEY, usuario_id bigint, quando timestamptz NOT NULL DEFAULT now(), acao text NOT NULL,
  normas_citadas text[] NOT NULL DEFAULT '{}', detalhe jsonb NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS documentos_gerados (
  id bigserial PRIMARY KEY, usuario_id bigint NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  conversa_id bigint REFERENCES conversas(id) ON DELETE SET NULL, tipo text NOT NULL, titulo text NOT NULL,
  conteudo bytea NOT NULL, criado_em timestamptz NOT NULL DEFAULT now());

-- ===== Processos enviados (Plano 3) =====
CREATE TABLE IF NOT EXISTS documentos_enviados (
  id bigserial PRIMARY KEY, usuario_id bigint NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  conversa_id bigint REFERENCES conversas(id) ON DELETE SET NULL, nome_original text NOT NULL,
  tipo text NOT NULL CHECK (tipo IN ('pdf', 'docx')), tamanho_bytes bigint NOT NULL, sha256 text NOT NULL,
  paginas_total int NOT NULL DEFAULT 0, paginas_processadas int NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'recebido'
    CHECK (status IN ('recebido', 'processando', 'pronto', 'parcial', 'erro', 'expirado')),
  erro text, sumario jsonb, criado_em timestamptz NOT NULL DEFAULT now(), expira_em timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS paginas_documento (
  documento_id bigint NOT NULL REFERENCES documentos_enviados(id) ON DELETE CASCADE, numero int NOT NULL,
  texto text NOT NULL,
  origem text NOT NULL CHECK (origem IN ('texto', 'ocr_gemini', 'ocr_tesseract', 'ocr_claude', 'ocr_omniroute', 'pendente_ocr', 'vazia')),
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('portuguese', f_normalizar(texto))) STORED,
  embedding vector(768), PRIMARY KEY (documento_id, numero));
CREATE INDEX IF NOT EXISTS paginas_documento_tsv ON paginas_documento USING gin(tsv);

-- Migração (Planos 5 e 8): bancos antigos não aceitam as origens 'ocr_claude' e 'ocr_omniroute'.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'paginas_documento_origem_check' AND pg_get_constraintdef(oid) LIKE '%ocr_omniroute%'
  ) THEN
    ALTER TABLE paginas_documento DROP CONSTRAINT IF EXISTS paginas_documento_origem_check;
    ALTER TABLE paginas_documento ADD CONSTRAINT paginas_documento_origem_check
      CHECK (origem IN ('texto', 'ocr_gemini', 'ocr_tesseract', 'ocr_claude', 'ocr_omniroute', 'pendente_ocr', 'vazia'));
  END IF;
END $$;

-- Identidade dos embeddings indexados (uma linha só): vetores de modelos diferentes nunca se misturam.
CREATE TABLE IF NOT EXISTS identidade_busca (
  id boolean PRIMARY KEY DEFAULT true CHECK (id),
  chave text NOT NULL,
  modelo text NOT NULL,
  dim int NOT NULL,
  gravado_em timestamptz NOT NULL DEFAULT now()
);

-- Reindexação para outro modelo em andamento (uma linha só): os vetores novos ficam em embedding_novo
-- (colunas-sombra criadas por seinfra-corpus reindexar) até a troca.
CREATE TABLE IF NOT EXISTS reindexacao (
  id boolean PRIMARY KEY DEFAULT true CHECK (id),
  chave text NOT NULL,
  modelo text NOT NULL,
  dim int NOT NULL,
  iniciado_em timestamptz NOT NULL DEFAULT now()
);

-- ===== Normas enviadas pela administração (Plano 7) =====
CREATE TABLE IF NOT EXISTS normas_enviadas (
  id text PRIMARY KEY, ficha jsonb NOT NULL, nome_original text NOT NULL, sha256 text NOT NULL,
  markdown text, relatorio jsonb, dispositivos jsonb,
  status text NOT NULL DEFAULT 'convertendo'
    CHECK (status IN ('convertendo', 'aguardando_aprovacao', 'erro', 'indexando', 'erro_cota', 'aprovada')),
  erro text, enviado_por bigint REFERENCES usuarios(id) ON DELETE SET NULL,
  criado_em timestamptz NOT NULL DEFAULT now(), atualizado_em timestamptz NOT NULL DEFAULT now());
