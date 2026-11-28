"""Divisão de uma norma em Markdown por dispositivo (artigo, preâmbulo, anexo)."""

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Dispositivo:
    norma_id: str
    ordem: int
    rotulo: str
    artigo: str | None
    parte: int
    hierarquia: list[str] = field(default_factory=list)
    texto: str = ""


_MARCACAO = re.compile(r"^[\s*#>_“”\"']+")
_ARTIGO = re.compile(r"^Art\.?\s*(\d+)\s*[ºo°]?\s*\.?\s*(?:-\s*([A-Z])(?![A-Za-z]))?(?![\dA-Za-z])")
_NUM_ARTIGO = re.compile(r"\s*(\d+)\s*[ºo°]?\s*\.?\s*(?:-\s*([A-Za-z]))?")
_NIVEIS = ["LIVRO", "PARTE", "TITULO", "CAPITULO", "SECAO", "SUBSECAO"]
_NIVEL = re.compile(r"^(LIVRO|PARTE|TITULO|CAPITULO|SUBSECAO|SECAO)\b", re.IGNORECASE)
_ANEXO = re.compile(r"^ANEXO\b\s*([IVXLC]+|\d+|[A-Z])?\b")


def normalizar_artigo(s: str) -> str:
    m = _NUM_ARTIGO.match(s)
    if not m:
        raise ValueError(f"Número de artigo inválido: {s!r}")
    numero, letra = m.group(1), m.group(2)
    return f"{numero}-{letra.upper()}" if letra else numero


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


_TAG_HTML = re.compile(r"</?[a-zA-Z][^>]*>")


def _limpa(linha: str) -> str:
    sem_tags = _TAG_HTML.sub("", linha)  # <u>ANEXO I</u>, <sup>, <br> dos PDFs convertidos
    return _MARCACAO.sub("", sem_tags).replace("**", "").replace("__", "").strip()


_COMPLEMENTO_NIVEL = re.compile(r"^\s*([IVXLC]+|\d+|UNIC[OA])\b", re.IGNORECASE)


def _nivel(limpa: str) -> int | None:
    """Nível hierárquico (TÍTULO, CAPÍTULO…) se a linha for cabeçalho: palavra-chave em maiúsculas
    ou seguida de numeral/ÚNICO. "título quando se submeterem…" no corpo do texto não é cabeçalho."""
    if len(limpa) >= 150:
        return None
    m = _NIVEL.match(_sem_acento(limpa))
    if not m:
        return None
    palavra = limpa[: m.end()]
    if not (palavra.isupper() or _COMPLEMENTO_NIVEL.match(_sem_acento(limpa[m.end():]))):
        return None
    return _NIVEIS.index(m.group(1).upper())


def _eh_titulo_de_nivel(limpa: str) -> bool:
    letras = [c for c in limpa if c.isalpha()]
    return bool(letras) and len(limpa) < 120 and all(c.isupper() for c in letras)


def _quebrar(texto: str, max_chars: int) -> list[str]:
    """Quebra em pedaços <= max_chars nos limites de parágrafo, depois de linha, depois por caractere."""
    if len(texto) <= max_chars:
        return [texto]
    for sep in ("\n\n", "\n"):
        blocos = texto.split(sep)
        if len(blocos) > 1:
            partes: list[str] = []
            atual = ""
            for b in blocos:
                candidato = f"{atual}{sep}{b}" if atual else b
                if len(candidato) <= max_chars:
                    atual = candidato
                    continue
                if atual:
                    partes.append(atual)
                atual = b
            if atual:
                partes.append(atual)
            return [p for parte in partes for p in _quebrar(parte, max_chars)]
    return [texto[i : i + max_chars] for i in range(0, len(texto), max_chars)]


_ADCT = "DISPOSICOES CONSTITUCIONAIS TRANSITORIAS"


def _prefixo_bloco(nome: str) -> str:
    return re.sub(r"\s+", "-", _sem_acento(nome).upper().strip())


def dividir(
    norma_id: str,
    markdown: str,
    max_chars: int = 6000,
    nomes_blocos: list[str] | None = None,
    alteradora: bool = False,
) -> list[Dispositivo]:
    """Divide por dispositivo.

    Quando a numeração de artigos recomeça (ADCT, regulamento anexo…), os artigos
    do novo bloco recebem o prefixo do nome do bloco (``ADCT-1``) para não colidirem.
    O bloco ADCT é detectado pelo título; os demais usam ``nomes_blocos`` em ordem
    (padrão ``"Bloco N"``).

    ``alteradora=True`` (norma que altera outra): artigo em itálico é redação citada e fica
    dentro do artigo corrente. Em textos consolidados o itálico marca a redação vigente.
    """
    nomes_blocos = list(nomes_blocos or [])
    n_bloco, nome_bloco, vistos = 1, None, set()
    linhas = markdown.splitlines()
    pilha: list[tuple[int, str]] = []
    blocos: list[tuple[str, str | None, list[str], list[str]]] = []  # rotulo, artigo, hierarquia, linhas
    atual: tuple[str, str | None, list[str], list[str]] = ("Preâmbulo", None, [], [])
    em_anexo = False
    i = 0
    while i < len(linhas):
        linha = linhas[i]
        limpa = _limpa(linha)
        m_anexo = _ANEXO.match(limpa) if len(limpa) < 150 else None
        # artigo em itálico (**_Art. 70._**) = redação citada por ato de alteração: fica no artigo corrente
        italico = alteradora and linha.lstrip(" #>*").startswith("_")
        citacao = linha.lstrip().startswith(">")  # bloco de citação: artigo de outra lei inserido/alterado
        m_art = None if (em_anexo or italico or citacao) else _ARTIGO.match(limpa)
        nivel = None if (em_anexo or m_art) else _nivel(limpa)

        if len(limpa) < 150 and _ADCT in _sem_acento(limpa).upper():
            n_bloco, nome_bloco, vistos = n_bloco + 1, "ADCT", set()
            pilha = [(-1, limpa)]
        elif m_anexo:
            blocos.append(atual)
            em_anexo = True
            sufixo = m_anexo.group(1)
            atual = (f"Anexo {sufixo}" if sufixo else "Anexo", None, [], [linha])
        elif m_art:
            blocos.append(atual)
            numero = f"{m_art.group(1)}-{m_art.group(2)}" if m_art.group(2) else m_art.group(1)
            citado = linha.lstrip(" *#>_").startswith(("“", '"', "'"))
            if numero == "1" and numero in vistos and not citado:
                n_bloco, vistos = n_bloco + 1, set()
                nome_bloco = nomes_blocos.pop(0) if nomes_blocos else f"Bloco {n_bloco}"
            vistos.add(numero)
            if nome_bloco:
                artigo, rotulo_art = f"{_prefixo_bloco(nome_bloco)}-{numero}", f"Art. {numero} — {nome_bloco}"
            else:
                artigo, rotulo_art = numero, f"Art. {numero}"
            atual = (rotulo_art, artigo, [r for _, r in pilha], [linha])
        elif nivel is not None:
            rotulo = limpa
            j = i + 1
            while j < len(linhas) and not linhas[j].strip():
                j += 1
            if j < len(linhas):
                prox = _limpa(linhas[j])
                if (
                    " — " not in rotulo
                    and _eh_titulo_de_nivel(prox)
                    and _nivel(prox) is None
                    and not _ARTIGO.match(prox)
                    and not _ANEXO.match(prox)
                ):
                    rotulo = f"{rotulo} — {prox}"
                    i = j
            pilha = [(n, r) for n, r in pilha if n < nivel] + [(nivel, rotulo)]
        else:
            atual[3].append(linha)
        i += 1
    blocos.append(atual)

    resultado: list[Dispositivo] = []
    for rotulo, artigo, hierarquia, ls in blocos:
        texto = "\n".join(ls).strip()
        if not texto:
            continue
        # reserva espaço para o prefixo "[rótulo — parte N]" das partes seguintes
        pedacos = [texto] if len(texto) <= max_chars else _quebrar(texto, max_chars - 80)
        for n, pedaco in enumerate(pedacos, start=1):
            if n > 1:
                pedaco = f"[{rotulo} — parte {n}]\n{pedaco}"
            resultado.append(
                Dispositivo(norma_id, len(resultado), rotulo, artigo, n, list(hierarquia), pedaco)
            )
    return resultado
