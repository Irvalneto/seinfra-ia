"""Extração e resolução de referências normativas explícitas ("art. 125 da Lei 14.133", "IN 22/2021", "LRF")."""

import re
import unicodedata
from dataclasses import dataclass

import psycopg

from ..corpus.chunker import normalizar_artigo


@dataclass
class Referencia:
    tipo: str | None
    numero: str | None
    ano: int | None
    artigo: str | None
    apelido: str | None


# Família canônica → valores possíveis de normas.tipo
TIPOS = {
    "lei": ["Lei", "Lei Ordinária"],
    "lc": ["Lei Complementar"],
    "decreto": ["Decreto"],
    "decreto-lei": ["Decreto-Lei"],
    "in": ["Instrução Normativa"],
    "resolucao": ["Resolução"],
    "ra": ["Resolução Administrativa"],
    "ato": ["Ato"],
    "cf": ["Constituição"],
}
_FAMILIA = {
    "lei complementar": "lc", "lc": "lc", "lcp": "lc",
    "decreto-lei": "decreto-lei", "decreto lei": "decreto-lei", "dl": "decreto-lei", "del": "decreto-lei",
    "decreto": "decreto", "dec": "decreto",
    "lei": "lei",
    "instrucao normativa": "in", "in": "in",
    "resolucao administrativa": "ra", "ra": "ra",
    "resolucao": "resolucao", "res": "resolucao",
    "ato": "ato",
}
# Apelidos reconhecidos no texto; a resolução casa com normas.apelidos (sem acento, minúsculas).
APELIDOS = [
    "lei de responsabilidade fiscal", "lrf", "lindb", "lei de introducao as normas do direito brasileiro",
    "lei de acesso a informacao", "lai", "lei de improbidade administrativa", "lei de improbidade",
    "nova lei de licitacoes", "lei de licitacoes e contratos", "lei anticorrupcao", "regimento interno",
    "lei organica do tcm", "constituicao do para", "constituicao estadual",
]

_NUM = r"(\d{1,3}(?:\.\d{3})+|\d+)"
_RE_NORMA = re.compile(
    r"\b(lei complementar|decreto[- ]lei|instrucao normativa|resolucao administrativa|resolucao|decreto|lei"
    r"|lcp?|dl|del|dec|in|ra|res|ato)\b\.?"
    # qualificador opcional: "Lei Federal nº", "Lei Complementar Federal", "IN TCM-PA nº", "Instrução Normativa do TCM-PA"
    r"(?:\s+(?:federal|estadual|municipal|(?:do\s+)?tcm[-/ ]?pa))?"
    r"\s*(?:n\s*[º°o]?\s*\.?\s*)?" + _NUM
    + r"(?:\s*/\s*(\d{4}|\d{2})\b)?(?:\s*,?\s*de\s+(?:\d{1,2}\s*[º°o]?\s+de\s+[a-z]+\s+de\s+)?(\d{4}))?"
)
# "cf." seguido de "art."/lei/número é "confira", não Constituição Federal
_RE_CF = re.compile(r"\b(constituicao federal|constituicao da republica|cf(?:/88)?)\b(?!\.\s*(?:arts?\b|artigo|lei|\d))")
# "art. N[, I | §§ 1º e 2º | inciso II, alínea “a” | caput | c/c art. M] da Lei X" liga à norma seguinte:
# o trecho entre o artigo e a norma é curto, não tem fim de frase e termina em "da/do/de/desta/na…".
_MAX_INTERVALO = 80
_RE_ABREVIACOES = re.compile(r"\barts?\.|\bn\s*[º°o]\s*\.?|\binc\.|\bc/c\b")
_RE_FIM_INTERVALO = re.compile(r"(?:\bd[aoe]s?|\bdest[ae]|\bnest[ae]|\bn[ao]s?)\s*$")


def _liga_adiante(t: str, fim_artigo: int, inicio_norma: int) -> bool:
    intervalo = t[fim_artigo:inicio_norma]
    if len(intervalo) > _MAX_INTERVALO:
        return False
    limpo = _RE_ABREVIACOES.sub(" ", intervalo)
    return not re.search(r"[.;:!?]", limpo) and bool(_RE_FIM_INTERVALO.search(limpo))


_RE_ADCT = re.compile(r"^\s*(?:,|do|da)?\s*adct\b")
_RE_ARTS = re.compile(r"\b(?:arts?|artigos?)\b\.?\s*((?:\d+\s*[º°o]?\s*(?:-\s*[a-z]\b)?\s*(?:,|\be\b|\ba\b)?\s*)+)")
_RE_ART_NUM = re.compile(r"(\d+)\s*[º°o]?\s*(?:-\s*([a-z])\b)?")
_RE_APELIDO = re.compile(r"\b(" + "|".join(re.escape(a) for a in sorted(APELIDOS, key=len, reverse=True)) + r")\b")


def dobrar(texto: str) -> str:
    """Minúsculas e sem acento, preservando o comprimento (1 caractere → 1 caractere)."""
    return "".join(unicodedata.normalize("NFD", c)[0].lower() for c in texto)


def _ano(s: str | None) -> int | None:
    if not s:
        return None
    n = int(s)
    return n if n >= 100 else (2000 + n if n <= 50 else 1900 + n)


def _num(s: str) -> str:
    return s.replace(".", "").lstrip("0") or "0"


def extrair_referencias(texto: str) -> list[Referencia]:
    t = dobrar(texto)
    normas: list[tuple[int, int, Referencia]] = []  # início, fim, ref sem artigo
    for m in _RE_NORMA.finditer(t):
        familia = _FAMILIA[m.group(1).replace("  ", " ")]
        normas.append((m.start(), m.end(), Referencia(familia, _num(m.group(2)), _ano(m.group(3) or m.group(4)), None, None)))
    for m in _RE_CF.finditer(t):
        normas.append((m.start(), m.end(), Referencia("cf", None, None, None, None)))
    for m in _RE_APELIDO.finditer(t):
        if not any(a <= m.start() < b for a, b, _ in normas):
            normas.append((m.start(), m.end(), Referencia(None, None, None, None, m.group(1))))
    normas.sort(key=lambda x: x[0])

    artigos: list[tuple[int, int, str, bool]] = []  # início, fim, artigo, é do ADCT
    for m in _RE_ARTS.finditer(t):
        adct = bool(_RE_ADCT.match(t[m.end():m.end() + 12]))
        for a in _RE_ART_NUM.finditer(m.group(1)):
            numero = normalizar_artigo(a.group(0))
            artigos.append((m.start(), m.end(), f"ADCT-{numero}" if adct else numero, adct))

    if not artigos:
        return [r for _, _, r in normas]

    usadas: set[int] = set()
    resultado: list[Referencia] = []
    for inicio, fim, artigo, adct in artigos:
        if adct:
            resultado.append(Referencia("cf", None, None, artigo, None))
            continue
        if not normas:
            resultado.append(Referencia(None, None, None, artigo, None))
            continue
        # "art. N da Lei X" liga à norma seguinte; "Lei X, art. N" / "LRF art. N" liga à anterior
        seguintes = [i for i, n in enumerate(normas) if n[0] >= fim]
        anteriores = [i for i, n in enumerate(normas) if n[1] <= inicio]
        if seguintes and _liga_adiante(t, fim, normas[seguintes[0]][0]):
            idx = seguintes[0]
        elif anteriores:
            idx = anteriores[-1]
        else:
            idx = seguintes[0]
        usadas.add(idx)
        base = normas[idx][2]
        resultado.append(Referencia(base.tipo, base.numero, base.ano, artigo, base.apelido))
    resultado += [r for i, (_, _, r) in enumerate(normas) if i not in usadas]
    return resultado


def _candidatos(conn: psycopg.Connection, tipos: list[str], numero: str, ano: int | None) -> list[str]:
    sql = "select id from normas where tipo = any(%s) and (ltrim(replace(numero, '.', ''), '0')) = %s"
    params: list = [tipos, numero]
    if ano is not None:
        sql += " and ano = %s"
        params.append(ano)
    return [r["id"] for r in conn.execute(sql, params)]


def resolver(conn: psycopg.Connection, ref: Referencia) -> str | None:
    if ref.apelido:
        linhas = conn.execute(
            "select id from normas where exists (select 1 from unnest(apelidos) a where lower(f_unaccent(a)) = %s)",
            (ref.apelido,),
        ).fetchall()
        return linhas[0]["id"] if len(linhas) == 1 else None
    if ref.tipo == "cf":
        linhas = conn.execute("select id from normas where tipo = 'Constituição' and orgao = 'União'").fetchall()
        return linhas[0]["id"] if len(linhas) == 1 else None
    if not ref.tipo or not ref.numero:
        return None
    ids = _candidatos(conn, TIPOS[ref.tipo], ref.numero, ref.ano)
    if not ids and ref.tipo == "lei":  # "Lei 101" costuma significar a LC 101
        ids = _candidatos(conn, TIPOS["lc"], ref.numero, ref.ano)
    return ids[0] if len(ids) == 1 else None
