"""Retenção: documentos enviados expiram (padrão 90 dias) — arquivo, páginas e sumário são apagados."""

from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb


def apagar_expirados(conn: psycopg.Connection, uploads_dir: Path) -> int:
    """A linha do documento fica (nome e datas), com status 'expirado', para o agente saber que ele expirou."""
    vencidos = conn.execute(
        "SELECT id, usuario_id, tipo, paginas_total FROM documentos_enviados WHERE expira_em < now() AND status <> 'expirado'"
    ).fetchall()
    for d in vencidos:
        (Path(uploads_dir) / f"{d['id']}.{d['tipo']}").unlink(missing_ok=True)
        conn.execute("DELETE FROM paginas_documento WHERE documento_id = %s", (d["id"],))
        conn.execute("UPDATE documentos_enviados SET status = 'expirado', sumario = NULL, erro = NULL WHERE id = %s", (d["id"],))
        conn.execute("INSERT INTO auditoria (usuario_id, acao, detalhe) VALUES (%s, 'documento_expirado', %s)",
                     (d["usuario_id"], Jsonb({"documento_id": d["id"], "paginas": d["paginas_total"]})))
        conn.commit()
    return len(vencidos)
