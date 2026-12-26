import os

import pytest


@pytest.fixture
def db():
    url = os.environ.get("SEINFRA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("SEINFRA_TEST_DATABASE_URL não definida")
    from seinfra.db.conn import aplicar_schema, connect

    conn = connect(url)
    aplicar_schema(conn)
    from seinfra.busca.identidade import ajustar_dimensao, dimensao_das_colunas, recriar_indice
    from seinfra.busca.reindexacao import cancelar

    cancelar(conn)  # colunas-sombra, gatilho e linha de uma reindexação deixada por outro teste
    conn.execute("TRUNCATE identidade_busca, reindexacao")
    conn.execute("UPDATE dispositivos SET embedding = NULL")
    conn.execute("UPDATE paginas_documento SET embedding = NULL")
    if dimensao_das_colunas(conn) != 768:
        ajustar_dimensao(conn, 768)
    recriar_indice(conn, 768)
    conn.execute(
        "TRUNCATE normas, dispositivos, usuarios, sessoes, tentativas_login, conversas, mensagens, "
        "auditoria, documentos_gerados, documentos_enviados, paginas_documento, normas_enviadas RESTART IDENTITY CASCADE"
    )
    conn.commit()
    yield conn
    conn.rollback()
    conn.close()


def escrever_md(tmp_path, corpo: str, id_: str = "norma-teste", **kw):
    from datetime import date

    from seinfra.corpus.frontmatter import escrever_norma_md
    from seinfra.corpus.modelos import Norma

    dados = dict(id=id_, titulo=f"Norma {id_}", tipo="Lei", numero="1", ano=2020, orgao="União",
                 ementa="Ementa de teste.", situacao="vigente", fonte_url="https://x", baixado_em=date(2026, 11, 28),
                 sha256="0" * 64)
    dados.update(kw)
    p = tmp_path / f"{id_}.md"
    escrever_norma_md(p, Norma(**dados), corpo)
    return p


@pytest.fixture
def md_exemplo(tmp_path):
    return escrever_md(tmp_path, "Preâmbulo da norma.\n\nArt. 1º Primeiro artigo.\n\nArt. 2º Segundo artigo.")


@pytest.fixture
def db_mini(db, tmp_path):
    """Três normas curtas indexadas com o FakeEmbedder."""
    from seinfra.busca.embeddings import FakeEmbedder
    from seinfra.busca.indexador import indexar_norma

    from seinfra.busca.identidade import IdentidadeEmbeddings, gravar_identidade

    e = FakeEmbedder()
    indexar_norma(db, e, escrever_md(
        tmp_path,
        "Art. 6º Para os fins desta Lei, consideram-se: empreitada por preço unitário, contratação da execução da obra por preço certo de unidades determinadas.\n\n"
        "Art. 125. Nas alterações unilaterais a que se refere o inciso I do caput do art. 124, o contratado será obrigado a aceitar acréscimos ou supressões de até 25% (vinte e cinco por cento) do valor inicial atualizado do contrato.",
        id_="lei-14133-2021", titulo="Lei nº 14.133, de 1º de abril de 2021", numero="14133", ano=2021,
        apelidos=["Nova Lei de Licitações"]))
    indexar_norma(db, e, escrever_md(
        tmp_path,
        "Art. 1º As informações de obras e serviços de engenharia serão remetidas unicamente por intermédio do sistema GEO-Obras.\n\n"
        "Art. 5º A medição de obra deve ser informada no GEO-Obras em até 30 dias.",
        id_="in-22-2021-tcmpa", titulo="Instrução Normativa nº 22/2021/TCMPA", tipo="Instrução Normativa",
        numero="22", ano=2021, orgao="TCM-PA"))
    indexar_norma(db, e, escrever_md(
        tmp_path,
        "Art. 65. Os contratos regidos por esta Lei poderão ser alterados, com as devidas justificativas.",
        id_="lei-8666-1993", titulo="Lei nº 8.666, de 21 de junho de 1993", numero="8666", ano=1993,
        situacao="revogada",
        nota_vigencia="Revogada pela Lei 14.133/2021; aplica-se apenas a contratos firmados sob sua vigência."))
    gravar_identidade(db, IdentidadeEmbeddings("fake", 768, "fake:768", "fake-768"))  # identidade da CLI de teste
    db.commit()
    return db


def criar_documento(db, paginas_total: int = 0, status: str = "recebido", tipo: str = "pdf", conversa: bool = True,
                    email: str = "dono@x.br") -> tuple[int, int, int | None]:
    """Cria usuário (se preciso), conversa e documento enviado; devolve (usuario_id, documento_id, conversa_id)."""
    u = db.execute("select id from usuarios where email=%s", (email,)).fetchone()
    uid = u["id"] if u else db.execute(
        "insert into usuarios (email, nome, senha_hash) values (%s,'Dono','h') returning id", (email,)).fetchone()["id"]
    cid = db.execute("insert into conversas (usuario_id, titulo) values (%s,'c') returning id", (uid,)).fetchone()["id"] if conversa else None
    did = db.execute(
        """insert into documentos_enviados (usuario_id, conversa_id, nome_original, tipo, tamanho_bytes, sha256,
           paginas_total, status, expira_em) values (%s,%s,'processo.pdf',%s,1,'h',%s,%s, now() + interval '90 days') returning id""",
        (uid, cid, tipo, paginas_total, status)).fetchone()["id"]
    db.commit()
    return uid, did, cid
