# Plano 1 — Acervo Normativo e Busca por Artigo — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Montar o acervo normativo da SEINFRA em Markdown (com frontmatter padronizado), dividi-lo por dispositivo e indexá-lo em PostgreSQL com busca híbrida (texto em português + embeddings Gemini), acessível por uma CLI e por funções Python que o agente (Plano 2) vai usar como ferramentas.

**Architecture:** Um `manifesto.yaml` declara cada norma e sua fonte (repo `ctresb/leis`, HTML do Planalto, PDF do TCM-PA/DOE ou arquivo local). O pipeline `montar` baixa/copía, converte para Markdown, grava o original + sha256 e gera um relatório de conversão. O pipeline `indexar` divide cada `.md` por artigo e grava em Postgres (`tsvector` + `pgvector`). A busca resolve referências explícitas ("art. 125 da Lei 14.133") de forma determinística e, para o resto, funde ranking textual e vetorial (RRF).

**Tech Stack:** Python 3.12, uv, pydantic v2, PyYAML, httpx, beautifulsoup4 + markdownify (HTML), pymupdf + pymupdf4llm (PDF), google-genai (embeddings e OCR), psycopg 3, PostgreSQL 16 + pgvector + unaccent, typer (CLI), pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md` (seções 5, 6.1, 6.2, 6.8)

## Global Constraints

- Python 3.12; dependências gerenciadas com `uv` em `backend/pyproject.toml`.
- Todo texto voltado ao usuário (CLI, relatórios) em português do Brasil.
- Frontmatter obrigatório de cada norma: `titulo`, `tipo`, `numero`, `ano`, `orgao` (um de `União`, `Pará`, `TCM-PA`, `Belém`), `ementa`, `situacao` (um de `vigente`, `revogada`, `parcialmente revogada`), `nota_vigencia`, `fonte_url`, `baixado_em`, `sha256`.
- Originais guardados em `corpus/_originais/<id>.<ext>`; relatórios em `corpus/_relatorios/<id>.md`.
- Modelos Gemini só por variável de ambiente: `SEINFRA_GEMINI_EMBED_MODEL` (padrão `gemini-embedding-001`), dimensão de embedding **fixa em 768** (casa com `vector(768)` no schema; `SEINFRA_EMBED_DIM` existe mas qualquer valor diferente de 768 é erro de configuração), `SEINFRA_GEMINI_OCR_MODEL` (padrão `gemini-2.5-flash`), chave em `GEMINI_API_KEY`.
- Banco por `SEINFRA_DATABASE_URL`; testes usam `SEINFRA_TEST_DATABASE_URL` e são pulados (skip) se ela não existir.
- Testes nunca chamam a API Gemini: usam `FakeEmbedder` e OCR falso.
- **Não contornar** o bloqueio antirrobô de `tcm.pa.gov.br`. Fontes do TCM-PA: `www.tcmpa.tc.br` e `tcm.ioepa.com.br`.
- Lei 8.666/93: `situacao: revogada`, `nota_vigencia: "Revogada pela Lei 14.133/2021; aplica-se apenas a contratos firmados sob sua vigência."`
- Lei 14.133/2021: texto integral do Planalto (`https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14133.htm`), **não** o arquivo do repo `ctresb/leis`.

## Review Focus

1. **Texto revogado do Planalto** (`<strike>`/`<s>`, codificação windows-1252) não pode aparecer como texto vigente → removido na conversão. Teste na Task 4.
2. **Variações de "Art."** (`Art. 1º`, `Art. 1o`, `**Art. 10.**`, `Art. 6º-A`, `Art 2°`) iniciam dispositivo; menção no meio da linha ("nos termos do art. 5º") **não**. Teste na Task 3.
3. **PDF escaneado/sem texto** não pode virar norma vazia silenciosamente → relatório aponta páginas sem texto e o indexador recusa norma com 0 dispositivos. Testes nas Tasks 5 e 7.
4. **Referência explícita em formatos variados** ("art. 125 da lei 14133", "Lei nº 14.133/21, art. 125", "IN 22/2021", "LRF art. 42", "IN nº 05/2025/TCMPA") resolve para a norma e o artigo certos. Teste na Task 8.
5. **Busca sem acento** ("licitacao", "medicao") encontra o mesmo que com acento. Teste na Task 9.

---

## File Structure

```
seinfra-ia/
  docker-compose.dev.yml              # Postgres 16 + pgvector para desenvolvimento
  backend/
    pyproject.toml
    seinfra/
      __init__.py
      config.py                       # Settings (env vars acima)
      db/
        schema.sql                    # extensões, tabelas, índices
        conn.py                       # connect(), aplicar_schema()
      corpus/
        modelos.py                    # Norma, EntradaManifesto, Dispositivo
        frontmatter.py                # ler/escrever .md com frontmatter
        manifesto.py                  # carregar manifesto.yaml
        fontes.py                     # obter bytes da fonte + sha256 + original
        converter.py                  # html/pdf/repo -> markdown
        chunker.py                    # markdown -> list[Dispositivo]
        relatorio.py                  # RelatorioConversao
        montar.py                     # orquestra fontes+converter+relatorio
      ocr.py                          # Ocr protocol + GeminiOcr
      busca/
        embeddings.py                 # Embedder protocol, GeminiEmbedder, FakeEmbedder
        indexador.py                  # indexar_norma()
        referencias.py                # parse e resolução de referências
        hibrida.py                    # buscar(), ler_dispositivo(), listar_normas()
        avaliacao.py                  # recall@k sobre perguntas-gabarito
      cli.py                          # seinfra-corpus montar|indexar|buscar|avaliar
    tests/
      conftest.py                     # fixture db (schema limpo), fake embedder
      fixtures/                       # html planalto, pdf digital, pdf sem texto, md
      test_*.py
  corpus/
    manifesto.yaml
    perguntas-gabarito.yaml
    uniao/  para/  tcm-pa/  belem/    # .md finais
    _originais/  _relatorios/  _entrada/   # _entrada = PDFs fornecidos pelo usuário
```

---

### Task 1: Esqueleto do backend, configuração e schema do banco

**Files:**
- Create: `backend/pyproject.toml`, `backend/seinfra/__init__.py`, `backend/seinfra/config.py`, `backend/seinfra/db/schema.sql`, `backend/seinfra/db/conn.py`, `docker-compose.dev.yml`, `backend/tests/conftest.py`, `.gitignore`
- Test: `backend/tests/test_db.py`

**Interfaces:**
- Produces:
  - `Settings` (pydantic-settings) com `database_url`, `gemini_api_key: str | None`, `embed_model`, `embed_dim: int`, `ocr_model`; `get_settings() -> Settings`.
  - `connect(url: str) -> psycopg.Connection` (autocommit off, row_factory dict_row, pgvector registrado).
  - `aplicar_schema(conn) -> None` (idempotente).
  - fixture pytest `db` → conexão com schema aplicado e tabelas truncadas; skip se `SEINFRA_TEST_DATABASE_URL` ausente.
  - Script `seinfra-corpus = "seinfra.cli:app"` em `[project.scripts]`.

Schema (`schema.sql`), valores fixos:
```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE OR REPLACE FUNCTION f_unaccent(text) RETURNS text
  LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT AS $$ SELECT public.unaccent('public.unaccent', $1) $$;
CREATE TABLE IF NOT EXISTS normas (
  id text PRIMARY KEY, titulo text NOT NULL, tipo text NOT NULL, numero text NOT NULL,
  ano int NOT NULL, orgao text NOT NULL, ementa text NOT NULL, situacao text NOT NULL,
  nota_vigencia text NOT NULL DEFAULT '', fonte_url text NOT NULL, sha256 text NOT NULL,
  apelidos text[] NOT NULL DEFAULT '{}', indexado_em timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS dispositivos (
  id bigserial PRIMARY KEY, norma_id text NOT NULL REFERENCES normas(id) ON DELETE CASCADE,
  ordem int NOT NULL, rotulo text NOT NULL, artigo text, parte int NOT NULL DEFAULT 1,
  hierarquia text[] NOT NULL DEFAULT '{}', texto text NOT NULL,
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('portuguese', f_unaccent(rotulo || ' ' || texto))) STORED,
  embedding vector(768));
CREATE INDEX IF NOT EXISTS dispositivos_tsv ON dispositivos USING gin(tsv);
CREATE INDEX IF NOT EXISTS dispositivos_emb ON dispositivos USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS dispositivos_norma_art ON dispositivos(norma_id, artigo);
```

- [ ] **Step 1: Subir Postgres de desenvolvimento.** `docker-compose.dev.yml` com imagem `pgvector/pgvector:pg16`, porta 5432, db `seinfra`, e um db `seinfra_test`. Se não houver Docker no ambiente, instalar `postgresql-16` + `postgresql-16-pgvector` via apt e criar os dois bancos. Verificar: `psql "$SEINFRA_TEST_DATABASE_URL" -c 'select 1'` → `1`.
- [ ] **Step 2: Escrever o teste que falha**

```python
def test_schema_cria_tabelas_e_extensoes(db):
    nomes = {r["tablename"] for r in db.execute("select tablename from pg_tables where schemaname='public'")}
    assert {"normas", "dispositivos"} <= nomes
    exts = {r["extname"] for r in db.execute("select extname from pg_extension")}
    assert {"vector", "unaccent"} <= exts

def test_schema_e_idempotente(db):
    from seinfra.db.conn import aplicar_schema
    aplicar_schema(db); aplicar_schema(db)  # não levanta
```
- [ ] **Step 3: Rodar** `cd backend && uv run pytest tests/test_db.py -v` → FAIL (módulo inexistente).
- [ ] **Step 4: Implementar** `pyproject.toml`, `config.py`, `conn.py`, `schema.sql`, `conftest.py`.
- [ ] **Step 5: Rodar** o mesmo comando → PASS.
- [ ] **Step 6: Commit** `git commit -m "feat(backend): esqueleto, configuração e schema do banco"`

---

### Task 2: Modelos, frontmatter e manifesto

**Files:**
- Create: `backend/seinfra/corpus/modelos.py`, `frontmatter.py`, `manifesto.py`
- Test: `backend/tests/test_frontmatter.py`, `backend/tests/test_manifesto.py`

**Interfaces:**
- Produces:
  - `Orgao = Literal["União","Pará","TCM-PA","Belém"]`; `Situacao = Literal["vigente","revogada","parcialmente revogada"]`.
  - `class Norma(BaseModel)`: `id: str` (slug `^[a-z0-9-]+$`), `titulo`, `tipo`, `numero: str`, `ano: int`, `orgao: Orgao`, `ementa: str`, `situacao: Situacao`, `nota_vigencia: str = ""`, `fonte_url: str`, `baixado_em: date`, `sha256: str`, `apelidos: list[str] = []`.
  - `class Fonte(BaseModel)`: `tipo: Literal["repo_leis","url_html","url_pdf","arquivo_local"]`, `caminho: str | None`, `url: str | None`, `paginas: str | None` (ex. `"3-8"`, só PDF), `inicio: str | None`, `fim: str | None` (marcadores literais para recortar o texto convertido; `fim` exclusivo).
  - `class EntradaManifesto(BaseModel)`: campos de `Norma` exceto `baixado_em`, `sha256`, `fonte_url` + `fonte: Fonte` + `destino: str` (caminho relativo a `corpus/`).
  - `ler_norma_md(path: Path) -> tuple[Norma, str]` (frontmatter, corpo); `escrever_norma_md(path: Path, norma: Norma, corpo: str) -> None`.
  - `carregar_manifesto(path: Path) -> list[EntradaManifesto]` — erro claro se `id` repetido ou `destino` repetido.

- [ ] **Step 1: Testes que falham**

```python
def test_ida_e_volta_frontmatter(tmp_path):
    n = Norma(id="lei-14133-2021", titulo="Lei nº 14.133, de 1º de abril de 2021", tipo="Lei", numero="14133",
              ano=2021, orgao="União", ementa="Lei de Licitações e Contratos Administrativos.",
              situacao="vigente", fonte_url="https://www.planalto.gov.br/x", baixado_em=date(2026,11,28),
              sha256="ab"*32, apelidos=["Nova Lei de Licitações"])
    p = tmp_path / "n.md"; escrever_norma_md(p, n, "# T\n\n**Art. 1º** Texto.")
    n2, corpo = ler_norma_md(p)
    assert n2 == n and corpo.strip() == "# T\n\n**Art. 1º** Texto."

def test_frontmatter_rejeita_orgao_invalido(tmp_path): ...  # orgao="TCE-PA" -> ValidationError
def test_manifesto_rejeita_id_duplicado(tmp_path): ...      # ValueError contendo o id
def test_manifesto_carrega_fonte_pdf_com_paginas(tmp_path): # paginas == "3-8", inicio/fim preservados
```
- [ ] **Step 2: Rodar** `uv run pytest tests/test_frontmatter.py tests/test_manifesto.py -v` → FAIL.
- [ ] **Step 3: Implementar** (YAML entre `---`; datas ISO; `allow_unicode=True`, `sort_keys=False`).
- [ ] **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(corpus): modelos, frontmatter e manifesto`

---

### Task 3: Divisão por dispositivo (chunker)

**Files:**
- Create: `backend/seinfra/corpus/chunker.py`
- Test: `backend/tests/test_chunker.py`

**Interfaces:**
- Produces:
  - `@dataclass Dispositivo`: `norma_id: str`, `ordem: int`, `rotulo: str` (ex. `"Art. 125"`, `"Art. 6-A"`, `"Preâmbulo"`, `"Anexo III"`), `artigo: str | None` (normalizado: `"125"`, `"6-A"`, `None` p/ preâmbulo/anexo), `parte: int`, `hierarquia: list[str]`, `texto: str`.
  - `dividir(norma_id: str, markdown: str, max_chars: int = 6000) -> list[Dispositivo]`.
  - `normalizar_artigo(s: str) -> str` (`"1º"`→`"1"`, `"1o"`→`"1"`, `"2°"`→`"2"`, `"6º-A"`→`"6-A"`, `"10."`→`"10"`).

Regras:
- Início de artigo: linha que, após remover `*`, `#`, `>` e espaços iniciais, casa `^Art\.?\s*(\d+)\s*[ºo°]?\s*(-\s*[A-Z])?\b`. Menção no meio da linha não inicia.
- Hierarquia: linhas que (sem marcação) começam com `TÍTULO`, `CAPÍTULO`, `SEÇÃO`, `SUBSEÇÃO`, `LIVRO` (case-insensitive, com ou sem acento) atualizam a pilha; nível inferior é descartado quando o superior muda. A linha seguinte junta-se ao rótulo do nível (`"CAPÍTULO I — DO ÂMBITO..."`) se estiver toda em maiúsculas, tiver < 120 chars e **não** for ela própria um nível, um artigo ou um anexo.
- `ANEXO` no início da linha encerra os artigos e abre dispositivo `"Anexo <X>"`.
- Texto antes do primeiro artigo → `"Preâmbulo"` (se não vazio).
- Dispositivo com mais de `max_chars` é quebrado em partes nos limites de parágrafo (`\n\n`), mesmo `rotulo`/`artigo`, `parte` 1..n.
- Cada `texto` começa com o próprio rótulo original (para o modelo citar).

- [ ] **Step 1: Testes que falham**

```python
MD = """# Lei X
O PRESIDENTE DA REPÚBLICA faço saber...
#### TÍTULO I — DISPOSIÇÕES PRELIMINARES
#### CAPÍTULO I
DO ÂMBITO DE APLICAÇÃO
**Art. 1º** Esta Lei estabelece normas, nos termos do art. 5º desta Lei.
Parágrafo único. Bla.
Art 2° Segundo.
**Art. 6º-A** Inserido.
Art. 10. Décimo.
CAPÍTULO II
Art. 11 Onze.
ANEXO III
Documentos mínimos...
"""
def test_artigos_variantes_e_mencao_no_meio():
    ds = dividir("x", MD)
    assert [d.rotulo for d in ds] == ["Preâmbulo","Art. 1","Art. 2","Art. 6-A","Art. 10","Art. 11","Anexo III"]
    assert "nos termos do art. 5º" in ds[1].texto and "Parágrafo único" in ds[1].texto

def test_hierarquia():
    ds = dividir("x", MD)
    assert ds[1].hierarquia == ["TÍTULO I — DISPOSIÇÕES PRELIMINARES", "CAPÍTULO I — DO ÂMBITO DE APLICAÇÃO"]
    assert ds[5].hierarquia == ["TÍTULO I — DISPOSIÇÕES PRELIMINARES", "CAPÍTULO II"]

def test_artigo_longo_em_partes():
    md = "Art. 6º Definições:\n\n" + "\n\n".join(f"{i} - termo {'x'*300}" for i in range(60))
    ds = dividir("x", md, max_chars=6000)
    assert len(ds) > 1 and {d.artigo for d in ds} == {"6"} and [d.parte for d in ds] == list(range(1, len(ds)+1))

@pytest.mark.parametrize("s,esp", [("1º","1"),("1o","1"),("2°","2"),("6º-A","6-A"),("10.","10"),("6 - A","6-A")])
def test_normalizar_artigo(s, esp): assert normalizar_artigo(s) == esp
```
- [ ] **Step 2: Rodar** `uv run pytest tests/test_chunker.py -v` → FAIL.
- [ ] **Step 3: Implementar** `dividir` e `normalizar_artigo`.
- [ ] **Step 4: Rodar** → PASS. Rodar também contra o `.md` real da Lei 4.320 do repo `ctresb/leis` (copiado para `tests/fixtures/lei-4320.md`): `assert` que os artigos 1..115 aparecem (exceto revogados sem texto).
- [ ] **Step 5: Commit** `feat(corpus): divisão de normas por dispositivo`

---

### Task 4: Fontes e conversão para Markdown (+ OCR)

**Files:**
- Create: `backend/seinfra/corpus/fontes.py`, `backend/seinfra/corpus/converter.py`, `backend/seinfra/ocr.py`
- Test: `backend/tests/test_converter.py`, `backend/tests/test_fontes.py`; fixtures `tests/fixtures/planalto_trecho.htm` (windows-1252, com `<strike>`), `pdf_digital.pdf`, `pdf_sem_texto.pdf` (gerados no próprio teste com pymupdf se preferir), `repo_leis_exemplo.md`

**Interfaces:**
- Consumes: `Fonte`, `EntradaManifesto` (Task 2).
- Produces:
  - `@dataclass Obtido`: `conteudo: bytes`, `extensao: str` (`"htm"|"pdf"|"md"`), `fonte_url: str`, `sha256: str`.
  - `obter(entrada: EntradaManifesto, raiz_corpus: Path, leis_repo: Path | None, http: httpx.Client) -> Obtido` — `repo_leis` lê `leis_repo / caminho`; `url_*` baixa com User-Agent identificando o projeto genericamente (`"seinfra-ia/0.1"`), timeout 60 s, 3 tentativas; `arquivo_local` lê `raiz_corpus / "_entrada" / caminho`. Grava `raiz_corpus/_originais/<id>.<ext>`.
  - `class Ocr(Protocol)`: `def texto_da_pagina(self, png: bytes) -> str`.
  - `class GeminiOcr` (usa `google-genai`, modelo `settings.ocr_model`, prompt: transcrever fielmente em português, preservar "Art.", numeração e tabelas em Markdown, sem comentários).
  - `@dataclass Convertido`: `markdown: str`, `paginas_sem_texto: list[int]` (1-based), `ementa_detectada: str | None`.
  - `converter(obtido: Obtido, fonte: Fonte, ocr: Ocr | None) -> Convertido`:
    - `md` (repo_leis): remove o frontmatter original; mantém o corpo; `ementa_detectada` = campo `ementa` do frontmatter original.
    - `htm`: decodifica pelo charset declarado (fallback windows-1252); **remove `<strike>`, `<s>` e `<del>` com conteúdo**; remove scripts/estilos/links de navegação; converte com markdownify (`heading_style="ATX"`).
    - `pdf`: respeita `fonte.paginas`; usa `pymupdf4llm.to_markdown(pages=...)`; página com < 50 caracteres não brancos é "sem texto": se `ocr` foi dado, renderiza a página (200 dpi) e usa `ocr.texto_da_pagina`; senão, registra em `paginas_sem_texto`.
    - Em todos: aplica recorte `fonte.inicio`/`fonte.fim` (primeira ocorrência; `ValueError` claro se o marcador não existir); normaliza quebras de linha e espaços.

- [ ] **Step 1: Testes que falham**

```python
def test_html_planalto_remove_texto_revogado_e_decodifica():
    c = converter(Obtido(FIX("planalto_trecho.htm").read_bytes(), "htm", "u", "h"), Fonte(tipo="url_html", url="u"), None)
    assert "Art. 75" in c.markdown and "licitação" in c.markdown       # acento correto
    assert "TEXTO REVOGADO DE TESTE" not in c.markdown                  # estava dentro de <strike>

def test_pdf_sem_texto_sem_ocr_registra_paginas():
    c = converter(obtido_pdf_sem_texto(), Fonte(tipo="url_pdf", url="u"), None)
    assert c.paginas_sem_texto == [1]

def test_pdf_sem_texto_com_ocr_usa_ocr():
    class OcrFalso:
        def texto_da_pagina(self, png): return "Art. 1º Texto via OCR."
    c = converter(obtido_pdf_sem_texto(), Fonte(tipo="url_pdf", url="u"), OcrFalso())
    assert "Texto via OCR" in c.markdown and c.paginas_sem_texto == []

def test_recorte_inicio_fim():
    # PDF digital com "INSTRUÇÃO NORMATIVA Nº 05/2025 ... RESOLUÇÃO Nº 99"
    c = converter(obtido_pdf_digital(), Fonte(tipo="url_pdf", url="u", inicio="INSTRUÇÃO NORMATIVA Nº 05/2025", fim="RESOLUÇÃO Nº 99"), None)
    assert c.markdown.startswith("INSTRUÇÃO NORMATIVA Nº 05/2025") and "RESOLUÇÃO Nº 99" not in c.markdown

def test_recorte_marcador_ausente_erro_claro(): ...  # ValueError com o marcador no texto

def test_repo_leis_remove_frontmatter_e_le_ementa(): ...

def test_obter_grava_original_e_sha256(tmp_path):  # usa httpx.MockTransport
    ...; assert (tmp_path/"_originais"/"in-22-2021.pdf").exists() and len(ob.sha256) == 64
```
- [ ] **Step 2: Rodar** `uv run pytest tests/test_converter.py tests/test_fontes.py -v` → FAIL.
- [ ] **Step 3: Implementar** `fontes.py`, `converter.py`, `ocr.py`.
- [ ] **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(corpus): obtenção de fontes, conversão para Markdown e OCR`

---

### Task 5: Relatório de conversão e orquestração `montar`

**Files:**
- Create: `backend/seinfra/corpus/relatorio.py`, `backend/seinfra/corpus/montar.py`
- Test: `backend/tests/test_relatorio.py`, `backend/tests/test_montar.py`

**Interfaces:**
- Consumes: `obter`, `converter`, `Convertido` (Task 4); `dividir` (Task 3); `escrever_norma_md`, `EntradaManifesto`, `Norma` (Task 2).
- Produces:
  - `@dataclass RelatorioConversao`: `norma_id`, `n_dispositivos: int`, `n_artigos: int`, `ultimo_artigo: int | None`, `lacunas: list[int]` (números inteiros ausentes entre 1 e o último artigo), `paginas_sem_texto: list[int]`, `alertas: list[str]`.
  - `gerar_relatorio(norma_id: str, conv: Convertido, dispositivos: list[Dispositivo]) -> RelatorioConversao`; `alertas` inclui `"Nenhum artigo detectado"` quando `n_artigos == 0` e `"Páginas sem texto: ..."` quando houver.
  - `relatorio_md(r: RelatorioConversao) -> str` (português, legível).
  - `montar_norma(entrada, raiz_corpus, leis_repo, http, ocr, hoje: date) -> RelatorioConversao` — obtém, converte, monta `Norma` (ementa do manifesto; se vazia, `ementa_detectada`), grava `corpus/<destino>` e `corpus/_relatorios/<id>.md`.

- [ ] **Step 1: Testes que falham**

```python
def test_lacunas_detectadas():
    ds = dividir("x", "Art. 1º a\nArt. 2º b\nArt. 4º d\nArt. 4º-A e\n")
    r = gerar_relatorio("x", Convertido("...", [], None), ds)
    assert r.n_artigos == 4 and r.ultimo_artigo == 4 and r.lacunas == [3]

def test_alerta_sem_artigos_e_paginas_sem_texto():
    r = gerar_relatorio("x", Convertido("texto qualquer", [2, 3], None), dividir("x", "texto qualquer"))
    assert "Nenhum artigo detectado" in r.alertas and any("2, 3" in a for a in r.alertas)

def test_montar_norma_grava_md_e_relatorio(tmp_path): ...  # entrada repo_leis com fixture; md tem frontmatter válido
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(corpus): relatório de conversão e montagem de normas`

---

### Task 6: Embeddings (Gemini e falso)

**Files:**
- Create: `backend/seinfra/busca/embeddings.py`
- Test: `backend/tests/test_embeddings.py`

**Interfaces:**
- Produces:
  - `class Embedder(Protocol)`: `dim: int`; `embed_documentos(textos: list[str]) -> list[list[float]]`; `embed_consulta(texto: str) -> list[float]`.
  - `class GeminiEmbedder(Embedder)`: `__init__(client: genai.Client, modelo: str, dim: int)`; usa `client.models.embed_content` com `task_type="RETRIEVAL_DOCUMENT"` / `"RETRIEVAL_QUERY"` e `output_dimensionality=dim`; lotes de 100; normaliza vetores (L2) quando `dim != 3072`; repete até 5x com backoff em erro 429/5xx.
  - `class FakeEmbedder(Embedder)`: `dim=768`; vetor determinístico por bag-of-words com hash (palavras sem acento, minúsculas, **sem stopwords** `de, da, do, das, dos, a, o, as, os, e, em, no, na, para, por, com`), normalizado — textos com palavras em comum ficam próximos.

- [ ] **Step 1: Testes que falham**

```python
def test_fake_embedder_similaridade():
    e = FakeEmbedder()
    a, b, c = e.embed_documentos(["medição de obra", "medicao da obra"]) + [e.embed_consulta("folha de pagamento")]
    assert cos(a, b) > 0.8 and cos(a, c) < 0.3 and len(a) == 768

def test_gemini_embedder_lotes_e_task_type():
    cliente = ClienteFalso()        # registra chamadas, devolve vetores 768
    g = GeminiEmbedder(cliente, "gemini-embedding-001", 768)
    g.embed_documentos([f"t{i}" for i in range(250)])
    assert [len(ch.contents) for ch in cliente.chamadas] == [100, 100, 50]
    assert cliente.chamadas[0].config.task_type == "RETRIEVAL_DOCUMENT"
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(busca): embeddings Gemini e embedder falso para testes`

---

### Task 7: Indexador

**Files:**
- Create: `backend/seinfra/busca/indexador.py`
- Test: `backend/tests/test_indexador.py`

**Interfaces:**
- Consumes: `connect`/fixture `db` (Task 1); `ler_norma_md`, `Norma` (Task 2); `dividir` (Task 3); `Embedder` (Task 6).
- Produces:
  - `class NormaVaziaError(Exception)`.
  - `indexar_norma(conn, embedder: Embedder, md_path: Path) -> int` — lê o `.md`, divide, **recusa com `NormaVaziaError` se nenhum dispositivo tiver `artigo` e a norma não tiver anexo** (mensagem cita o id), faz upsert em `normas`, apaga os dispositivos anteriores da norma e insere os novos com embeddings, tudo numa transação. Retorna o nº de dispositivos. O texto embutido é `f"{titulo} — {rotulo}\n{' > '.join(hierarquia)}\n{texto}"`.

- [ ] **Step 1: Testes que falham**

```python
def test_indexa_e_reindexa_sem_duplicar(db, md_exemplo):
    e = FakeEmbedder()
    assert indexar_norma(db, e, md_exemplo) == 3
    assert indexar_norma(db, e, md_exemplo) == 3
    assert db.execute("select count(*) n from dispositivos").fetchone()["n"] == 3

def test_recusa_norma_sem_artigos(db, tmp_path):
    p = md_com_corpo(tmp_path, "Texto sem nenhum artigo.")
    with pytest.raises(NormaVaziaError, match="norma-teste"): indexar_norma(db, FakeEmbedder(), p)
    assert db.execute("select count(*) n from normas").fetchone()["n"] == 0
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(busca): indexação de normas no Postgres`

---

### Task 8: Referências explícitas

**Files:**
- Create: `backend/seinfra/busca/referencias.py`
- Test: `backend/tests/test_referencias.py`

**Interfaces:**
- Consumes: tabela `normas` (Task 7).
- Produces:
  - `@dataclass Referencia`: `tipo: str | None` (família canônica: `"lei"`, `"lc"`, `"decreto"`, `"decreto-lei"`, `"in"`, `"resolucao"`, `"ra"`, `"ato"`, `"cf"`), `numero: str | None` (sem pontos), `ano: int | None` (2 dígitos → 19xx/20xx), `artigo: str | None` (normalizado via `normalizar_artigo`), `apelido: str | None`.
  - `extrair_referencias(texto: str) -> list[Referencia]` — reconhece `Lei nº 14.133/2021`, `lei 14133`, `Lei Complementar 101`, `LC 101/2000`, `Decreto 7.983/2013`, `DL 4.657`, `IN 22/2021`, `IN nº 05/2025/TCMPA`, `Instrução Normativa nº 02/2019`, `Resolução 11.535/2014`, `RA 40/2017`, `Ato 23/2020`, `CF`, `Constituição Federal`, apelidos (`LRF`, `LINDB`, `LAI`, `Lei de Improbidade`, `Nova Lei de Licitações`), e `art. 125`/`artigo 125`/`arts. 124 e 125` associados à norma mais próxima na mesma frase.
  - `resolver(conn, ref: Referencia) -> str | None` — devolve `norma_id` casando `tipo` (mapa família→valores de `normas.tipo`), `numero` e, se dado, `ano`; ou apelido em `normas.apelidos` (sem acento, case-insensitive). Ambíguo sem ano → `None`.

- [ ] **Step 1: Testes que falham** (com fixture que indexa normas mínimas `lei-14133-2021` [tipo `Lei`, apelidos `Nova Lei de Licitações`], `lcp-101-2000` [tipo `Lei Complementar`, apelidos `LRF`], `in-22-2021-tcmpa`, `in-05-2025-tcmpa`)

```python
@pytest.mark.parametrize("texto,norma,artigo", [
    ("art. 125 da lei 14133", "lei-14133-2021", "125"),
    ("Lei nº 14.133/21, art. 125", "lei-14133-2021", "125"),
    ("o que diz a IN 22/2021?", "in-22-2021-tcmpa", None),
    ("LRF art. 42", "lcp-101-2000", "42"),
    ("IN nº 05/2025/TCMPA, artigo 3º", "in-05-2025-tcmpa", "3"),
    ("Nova Lei de Licitações, art. 6º-A", "lei-14133-2021", "6-A"),
])
def test_referencias_resolvem(db_normas_minimas, texto, norma, artigo):
    refs = extrair_referencias(texto)
    assert resolver(db_normas_minimas, refs[0]) == norma and refs[0].artigo == artigo

def test_sem_referencia(): assert extrair_referencias("como fazer um aditivo de prazo?") == []
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(busca): extração e resolução de referências normativas`

---

### Task 9: Busca híbrida e leitura de dispositivos

**Files:**
- Create: `backend/seinfra/busca/hibrida.py`
- Test: `backend/tests/test_hibrida.py`

**Interfaces:**
- Consumes: `Embedder` (6), `extrair_referencias`, `resolver` (8), tabelas (7).
- Produces (usado como ferramenta pelo agente no Plano 2):
  - `@dataclass Filtros`: `orgaos: list[Orgao] | None`, `norma_ids: list[str] | None`, `incluir_revogadas: bool = True`.
  - `@dataclass Resultado`: `norma_id`, `norma_titulo`, `rotulo`, `artigo: str | None`, `parte: int`, `hierarquia: list[str]`, `texto`, `situacao`, `nota_vigencia`, `fonte_url`, `score: float`, `origem: Literal["referencia","hibrida"]`.
  - `buscar(conn, embedder, consulta: str, filtros: Filtros | None = None, k: int = 8) -> list[Resultado]`:
    1. Referências explícitas resolvidas com artigo → todas as partes do artigo vão primeiro (`origem="referencia"`, score 1.0); referência só à norma → restringe a busca àquela norma.
    2. Texto: `websearch_to_tsquery('portuguese', f_unaccent(consulta))`, `ts_rank_cd`, top 30.
    3. Vetor: `embedding <=> :q`, top 30.
    4. Fusão RRF `score = Σ 1/(60 + rank)`; sem duplicar o que veio do passo 1; corta em `k`.
  - `ler_dispositivo(conn, norma_id: str, artigo: str) -> list[Resultado]` (todas as partes, ordem crescente; `[]` se não existe).
  - `listar_normas(conn, orgao: Orgao | None = None) -> list[dict]` (id, titulo, tipo, numero, ano, orgao, ementa, situacao, nota_vigencia).

- [ ] **Step 1: Testes que falham** (fixture indexa 3 normas curtas com FakeEmbedder: uma com "Art. 125 ... alterações contratuais ... acréscimos ou supressões", uma IN com "medição ... GEO-Obras", uma revogada)

```python
def test_referencia_explicita_vem_primeiro(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "o que diz o art. 125 da Lei 14.133?")
    assert (r[0].norma_id, r[0].artigo, r[0].origem) == ("lei-14133-2021", "125", "referencia")

def test_busca_sem_acento_igual_com_acento(db_mini):
    e = FakeEmbedder()
    com = [x.rotulo for x in buscar(db_mini, e, "medição GEO-Obras")]
    sem = [x.rotulo for x in buscar(db_mini, e, "medicao geo-obras")]
    assert com[0] == sem[0] and com[0].startswith("Art.")

def test_filtro_exclui_revogadas(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "contratos", Filtros(incluir_revogadas=False))
    assert all(x.situacao != "revogada" for x in r)

def test_resultado_traz_vigencia(db_mini): ...  # norma revogada retorna nota_vigencia preenchida
def test_ler_dispositivo_inexistente(db_mini): assert ler_dispositivo(db_mini, "lei-14133-2021", "999") == []
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(busca): busca híbrida, leitura de dispositivo e listagem de normas`

---

### Task 10: CLI e avaliação por perguntas-gabarito

**Files:**
- Create: `backend/seinfra/cli.py`, `backend/seinfra/busca/avaliacao.py`, `corpus/perguntas-gabarito.yaml`
- Test: `backend/tests/test_cli.py`, `backend/tests/test_avaliacao.py`

**Interfaces:**
- Consumes: tudo acima.
- Produces:
  - `seinfra-corpus montar [--ids a,b] [--ocr] [--leis-repo PATH]` → para cada entrada: `montar_norma`; imprime tabela id | artigos | lacunas | páginas sem texto | alertas; código de saída 1 se alguma norma tiver alerta `"Nenhum artigo detectado"`.
  - `seinfra-corpus indexar [--ids a,b]` → `indexar_norma` em cada `.md` do manifesto; imprime nº de dispositivos; continua nas demais se uma falhar e sai com 1 no fim.
  - `seinfra-corpus buscar "consulta" [-k 8] [--orgao TCM-PA]` → imprime rótulo, norma, situação e 300 primeiros caracteres.
  - `seinfra-corpus avaliar [--k 8]` → lê `perguntas-gabarito.yaml` (`- pergunta: str; esperado: [{norma: id, artigo: str|null}]`), calcula `recall@k` (fração das perguntas em que **algum** esperado aparece no top-k) e lista as que falharam.
  - `avaliar(conn, embedder, perguntas: list[dict], k: int) -> tuple[float, list[str]]`.
  - O embedder da CLI é `GeminiEmbedder`, a não ser que `SEINFRA_FAKE_EMBEDDER=1` (usado nos testes).

`perguntas-gabarito.yaml` inicial (10 perguntas; o usuário completará até ~30):
```yaml
- pergunta: Qual o limite de acréscimo em contrato de obra por aditivo?
  esperado: [{norma: lei-14133-2021, artigo: "125"}]
- pergunta: Obras e serviços de engenharia devem ser enviados ao TCM-PA por qual sistema?
  esperado: [{norma: in-22-2021-tcmpa, artigo: null}, {norma: ra-40-2017-tcmpa, artigo: null}]
- pergunta: Quais as competências da unidade de controle interno municipal segundo o TCM-PA?
  esperado: [{norma: in-05-2025-tcmpa, artigo: null}]
- pergunta: É obrigatória a ART na execução de obra?
  esperado: [{norma: lei-6496-1977, artigo: "1"}]
- pergunta: Quais as finalidades do sistema de controle interno na Constituição?
  esperado: [{norma: cf-1988, artigo: "74"}]
- pergunta: O que é o regime de execução empreitada por preço unitário?
  esperado: [{norma: lei-14133-2021, artigo: "6"}]
- pergunta: Como deve ser feita a liquidação da despesa?
  esperado: [{norma: lei-4320-1964, artigo: "63"}]
- pergunta: Pode-se contrair despesa nos dois últimos quadrimestres do mandato sem disponibilidade de caixa?
  esperado: [{norma: lcp-101-2000, artigo: "42"}]
- pergunta: Como se elabora o orçamento de referência de obras com recursos federais?
  esperado: [{norma: dec-7983-2013, artigo: null}]
- pergunta: Quais documentos mínimos devem ser inseridos no Mural de Licitações?
  esperado: [{norma: res-43-2017-tcmpa, artigo: null}, {norma: in-22-2021-tcmpa, artigo: null}]
```

- [ ] **Step 1: Testes que falham**

```python
def test_avaliar_recall(db_mini):
    perguntas = [{"pergunta": "art. 125 da Lei 14.133", "esperado": [{"norma": "lei-14133-2021", "artigo": "125"}]},
                 {"pergunta": "tema inexistente", "esperado": [{"norma": "nao-existe", "artigo": None}]}]
    rec, falhas = avaliar(db_mini, FakeEmbedder(), perguntas, k=8)
    assert rec == 0.5 and falhas == ["tema inexistente"]

def test_cli_montar_sai_1_com_norma_sem_artigos(tmp_path, monkeypatch): ...  # CliRunner, manifesto com arquivo_local sem artigos
def test_cli_buscar_imprime_rotulo(db_mini, monkeypatch): ...               # SEINFRA_FAKE_EMBEDDER=1; saída contém "Art. 125"
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** `uv run pytest -v` (suíte inteira) → PASS.
- [ ] **Step 5: Commit** `feat(cli): montar, indexar, buscar e avaliar o acervo`

---

### Task 11: Manifesto real e construção do acervo

Tarefa de dados: preenche o `manifesto.yaml` com as normas da seção 5 do spec, monta, revisa e indexa.

**Files:**
- Create: `corpus/manifesto.yaml`, `corpus/**/*.md`, `corpus/_originais/*`, `corpus/_relatorios/*.md`
- Modify: `corpus/perguntas-gabarito.yaml` (ajustar ids se mudarem)

**Interfaces:**
- Consumes: CLI (Task 10). Clone esparso do `ctresb/leis` em `/home/user/ctresb/leis` (já existe com os arquivos abaixo).

Ids e fontes (fixos):

| id | orgao | fonte |
|---|---|---|
| `cf-1988` (apelidos: CF, Constituição Federal) | União | repo_leis `constituicao.md` |
| `ce-pa-1989` (Constituição do Pará) | Pará | repo_leis `estaduais/PA/constituicao/1989/constituicao-pa.md` |
| `lc-pa-109-2016` (Lei Orgânica do TCM-PA) | Pará | repo_leis `estaduais/PA/leis-complementares/2016/lc-109-2016-lei109_2016_28561.md` |
| `lei-14133-2021` (Nova Lei de Licitações) | União | url_html Planalto `l14133.htm` |
| `lei-4320-1964` | União | repo_leis `federal/leis-ordinarias/1964/lei-4320-1964-03-17.md` |
| `lcp-101-2000` (LRF) | União | repo_leis `federal/leis-complementares/2000/lcp-101-2000-05-04.md` |
| `lcp-131-2009` | União | repo_leis `federal/leis-complementares/2009/lcp-131-2009-05-27.md` |
| `lei-8429-1992` (Lei de Improbidade) | União | repo_leis `federal/leis-ordinarias/1992/lei-8429-1992-06-02.md` |
| `lei-12846-2013` (Lei Anticorrupção) | União | repo_leis `federal/leis-ordinarias/2013/lei-12846-2013-08-01.md` |
| `lei-12527-2011` (LAI) | União | repo_leis `federal/leis-ordinarias/2011/lei-12527-2011-11-18.md` |
| `del-4657-1942` (LINDB) | União | repo_leis `federal/decretos-lei/1942/del-4657-1942-09-04.md` |
| `dec-7983-2013` | União | repo_leis `federal/decretos/2013/dec-7983-2013-04-08.md` |
| `lei-5194-1966` | União | repo_leis `federal/leis-ordinarias/1966/lei-5194-1966-12-24.md` |
| `lei-6496-1977` | União | repo_leis `federal/leis-ordinarias/1977/lei-6496-1977-12-07.md` |
| `lei-12378-2010` | União | repo_leis `federal/leis-ordinarias/2010/lei-12378-2010-12-31.md` |
| `lei-9784-1999` | União | repo_leis `federal/leis-ordinarias/1999/lei-9784-1999-01-29.md` |
| `lei-8666-1993` (revogada — ver Global Constraints) | União | repo_leis `federal/leis-ordinarias/1993/lei-8666-1993-06-21.md` |
| `in-22-2021-tcmpa`, `in-11-2021-tcmpa`, `in-02-2019-tcmpa`, `in-19-2020-tcmpa`, `in-01-2020-tcmpa` | TCM-PA | url_pdf — links da tabela em `https://www.tcmpa.tc.br/doe/publicacao/instrucoes` (paginação `?Tbpublicacao_page=N`) |
| `in-05-2025-tcmpa`, `in-10-2025-tcmpa`, `in-06-2025-tcmpa` | TCM-PA | url_pdf DOE `https://tcm.ioepa.com.br/diarios/2025/2025.12.10.DOE.pdf` e edições vizinhas, com `paginas` + `inicio`/`fim` |
| `ato-23-2020-tcmpa` (Regimento Interno), `ra-40-2017-tcmpa`, `res-11535-2014-tcmpa`, `res-11832-2015-tcmpa`, `res-43-2017-tcmpa` | TCM-PA | url_pdf em `https://www.tcmpa.tc.br/doe/publicacao/atosadministrativos` ou no DOE |

Municipais (Belém) entram como `arquivo_local` em `corpus/_entrada/` quando o usuário enviar os PDFs — fora do escopo de conclusão desta task.

- [ ] **Step 1: Localizar os PDFs do TCM-PA.** Para cada id TCM-PA, encontrar a URL (listagens acima; para 2025, baixar as edições do DOE de nov–dez/2025 e localizar o ato com `pymupdf` buscando o título). Registrar `url`, `paginas`, `inicio`, `fim` no manifesto. Se um ato não for encontrado em nenhuma das duas fontes, deixá-lo comentado no manifesto com a nota `# NÃO LOCALIZADO` e listá-lo no relatório final ao usuário.
- [ ] **Step 2: Pedir a chave do Gemini** (formulário seguro, host `generativelanguage.googleapis.com`) — necessária para OCR e embeddings.
- [ ] **Step 3: Rodar** `uv run seinfra-corpus montar --ocr --leis-repo /home/user/ctresb/leis`. Esperado: código 0; nenhuma norma com "Nenhum artigo detectado".
- [ ] **Step 4: Revisar relatórios.** Para cada `corpus/_relatorios/*.md` com `lacunas`, abrir a norma e confirmar se o artigo ausente foi revogado/vetado (aceitável) ou se o chunker falhou (corrigir chunker com novo teste na Task 3 e remontar). Conferência obrigatória da `lei-14133-2021`: 194 artigos, `ultimo_artigo == 194`.
- [ ] **Step 5: Rodar** `uv run seinfra-corpus indexar` → código 0.
- [ ] **Step 6: Rodar** `uv run seinfra-corpus avaliar` → `recall@8 >= 0.8`. Se menor, analisar as falhas (chunk errado? apelido faltando? termo ausente?) e ajustar antes de seguir.
- [ ] **Step 7: Commit** `feat(corpus): acervo normativo inicial da SEINFRA` (inclui `.md`, relatórios e originais; originais > 20 MB ficam fora do git e listados no `.gitignore` com a URL no manifesto).

---

## Roteiro dos próximos planos (escritos quando este terminar)

- **Plano 2 — Agente e API:** harness em arquivos (`harness/` no layout Harness²), loader e composição do prompt, ferramentas (`buscar_normas`, `ler_dispositivo`, `listar_normas`) sobre as funções da Task 9, function calling do Gemini com streaming, FastAPI, login (usuário único, hash de senha, sessão), histórico de conversas, auditoria, exportação DOCX.
- **Plano 3 — Processos enviados:** upload PDF/DOCX, divisão por página, texto nativo + OCR Gemini (reusa `seinfra/ocr.py`), índice por página, `buscar_no_processo`/`ler_documento_enviado`, sumário do processo, processamento assíncrono com progresso, retenção de 90 dias.
- **Plano 4 — Interface:** Next.js com a skill designer-senior (login, chat com citações, painel de artigo, envio de processo, navegador do acervo, admin de normas com revisão do relatório de conversão).
- **Plano 5 — Implantação:** VM + Docker Compose (Postgres+pgvector, backend, frontend, Caddy HTTPS), backups do banco, variáveis de ambiente, guia de operação.
