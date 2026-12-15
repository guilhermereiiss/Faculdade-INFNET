"""
Camada de Memória — Exercício 13: Memória persistente de curto prazo (SQLiteSession)
e memória de longo prazo indexada por cliente (MemoriaLongoPrazoSQLite).
"""

import asyncio
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from agents import Agent, Runner, SQLiteSession

from config_agente import (
    DIRETORIO_BASE,
    INSTRUCOES_POLITICA,
    configurar_ambiente,
    obter_modelo_llm,
)

DB_SESSOES_PADRAO = DIRETORIO_BASE / "sessoes_teleconnect.db"
DB_LONGO_PRAZO_PADRAO = DIRETORIO_BASE / "memoria_longo_prazo.db"

STOPWORDS_PT = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "no", "na",
    "nos", "nas", "para", "por", "com", "sem", "um", "uma", "que", "se", "sobre",
    "este", "esta", "esse", "essa", "cliente", "teleconnect", "qual", "como",
}

PALAVRAS_TOPICO = {
    "retencao": {"desconto", "oferta", "reter", "retencao", "migracao", "plano", "beneficio"},
    "churn": {"churn", "cancelar", "cancelamento", "risco", "probabilidade", "sair"},
    "cobranca": {"fatura", "valor", "cobranca", "multa", "debito", "boleto", "check", "pagamento"},
    "suporte": {"suporte", "fibra", "internet", "reclamacao", "tecnico", "queda", "instabilidade"},
}


def criar_sessao_sqlite(
    session_id: str,
    db_path: Path | str = DB_SESSOES_PADRAO,
) -> SQLiteSession:
    """Cria ou reidrata uma SQLiteSession persistida em disco pelo OpenAI Agents SDK."""
    return SQLiteSession(session_id=session_id, db_path=str(db_path))


def _normalizar_texto(texto: str) -> str:
    """Remove acentos e converte para minúsculas para comparação lexical consistente."""
    sem_acentos = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return sem_acentos.lower()


def _tokenizar(texto: str) -> set[str]:
    palavras = re.findall(r"[a-z0-9]+", _normalizar_texto(texto))
    return {p for p in palavras if len(p) > 2 and p not in STOPWORDS_PT}


def inferir_topico(texto: str) -> str:
    """Classifica o tópico predominante de uma interação para recuperação temática."""
    tokens = _tokenizar(texto)
    melhor_topico = "geral"
    maior_overlap = 0
    for topico, termos in PALAVRAS_TOPICO.items():
        overlap = len(tokens & termos)
        if overlap > maior_overlap:
            maior_overlap = overlap
            melhor_topico = topico
    return melhor_topico


class MemoriaLongoPrazoSQLite:
    """Memória de longo prazo por cliente com recuperação híbrida (relevância temática + recência + criticidade)."""

    def __init__(self, db_path: Path | str = DB_LONGO_PRAZO_PADRAO) -> None:
        self.db_path = Path(db_path)
        self._inicializar_tabela()

    def _inicializar_tabela(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS interacoes_clientes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL,
                    topico TEXT NOT NULL,
                    pergunta TEXT NOT NULL,
                    resumo_resposta TEXT NOT NULL,
                    categoria_risco TEXT,
                    probabilidade_churn REAL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_interacoes_customer ON interacoes_clientes(customer_id)"
            )

    def registrar_interacao(
        self,
        customer_id: str,
        session_id: str,
        pergunta: str,
        resumo_resposta: str,
        categoria_risco: str | None = None,
        probabilidade_churn: float | None = None,
        topico: str | None = None,
    ) -> None:
        """Persiste uma interação associada a um cliente específico."""
        topico_final = topico or inferir_topico(f"{pergunta} {resumo_resposta}")
        agora = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO interacoes_clientes (
                    customer_id, session_id, timestamp_utc, topico,
                    pergunta, resumo_resposta, categoria_risco, probabilidade_churn
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    customer_id,
                    session_id,
                    agora,
                    topico_final,
                    pergunta,
                    resumo_resposta,
                    categoria_risco,
                    probabilidade_churn,
                ),
            )

    def recuperar_relevantes(
        self,
        customer_id: str,
        consulta_atual: str,
        limite: int = 3,
    ) -> list[dict[str, object]]:
        """Recupera as interações mais relevantes de um cliente usando score híbrido.

        Critério de relevância:
        - Isolamento estrito por customer_id.
        - Score composto = 0.50 * similaridade_tematica_lexical
                         + 0.30 * recencia_normalizada
                         + 0.20 * bonus_criticidade_operacional (risco alto ou tópico idêntico).
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            linhas = conn.execute(
                """
                SELECT id, customer_id, session_id, timestamp_utc, topico,
                       pergunta, resumo_resposta, categoria_risco, probabilidade_churn
                FROM interacoes_clientes
                WHERE customer_id = ?
                ORDER BY id ASC
                """,
                (customer_id,),
            ).fetchall()

        if not linhas:
            return []

        tokens_consulta = _tokenizar(consulta_atual)
        topico_consulta = inferir_topico(consulta_atual)
        total = len(linhas)
        pontuadas = []

        for posicao, linha in enumerate(linhas, start=1):
            tokens_hist = _tokenizar(f"{linha['pergunta']} {linha['resumo_resposta']}")
            uniao = tokens_consulta | tokens_hist
            jaccard = (len(tokens_consulta & tokens_hist) / len(uniao)) if uniao else 0.0
            recencia = posicao / total
            bonus_topico = 0.5 if linha["topico"] == topico_consulta else 0.0
            bonus_risco = 0.5 if (linha["categoria_risco"] or "").lower() == "alto" else 0.0
            criticidade = bonus_topico + bonus_risco

            score = round(0.50 * jaccard + 0.30 * recencia + 0.20 * criticidade, 4)
            item = dict(linha)
            item["score_relevancia"] = score
            pontuadas.append(item)

        pontuadas.sort(key=lambda x: (x["score_relevancia"], x["id"]), reverse=True)
        return pontuadas[:limite]

    def formatar_contexto_memoria(
        self,
        customer_id: str,
        consulta_atual: str,
        limite: int = 3,
    ) -> str:
        """Formata as memórias recuperadas em um bloco textual auditável para o agente."""
        memorias = self.recuperar_relevantes(customer_id, consulta_atual, limite=limite)
        if not memorias:
            return ""

        linhas_ctx = [
            f"[Memória de longo prazo recuperada para o cliente {customer_id}]:"
        ]
        for mem in memorias:
            prob_txt = (
                f" | prob_churn={mem['probabilidade_churn']:.2%}"
                if mem["probabilidade_churn"] is not None
                else ""
            )
            risco_txt = f" | risco={mem['categoria_risco']}" if mem["categoria_risco"] else ""
            linhas_ctx.append(
                f"- (sessão={mem['session_id']} | tópico={mem['topico']} | "
                f"relevância={mem['score_relevancia']:.2f}{risco_txt}{prob_txt}) "
                f"Pergunta anterior: {mem['pergunta']} -> Decisão/Resumo: {mem['resumo_resposta']}"
            )
        return "\n".join(linhas_ctx)


async def demonstrar_memorias() -> None:
    """Demonstra persistência da SQLiteSession entre execuções e memória de longo prazo entre sessões."""
    configurar_ambiente()

    db_sessoes = DIRETORIO_BASE / "demo_ex13_sessoes.db"
    db_longo = DIRETORIO_BASE / "demo_ex13_longo_prazo.db"
    for arq in (db_sessoes, db_longo):
        if arq.exists():
            arq.unlink()

    agente = Agent(
        name="AgenteMemoriaTeleConnect",
        instructions=(
            f"{INSTRUCOES_POLITICA}\n\n"
            "Quando o prompt incluir um bloco '[Memória de longo prazo recuperada...]', "
            "utilize e referencie explicitamente esse histórico anterior do cliente para evitar "
            "repetir perguntas ou ofertas já feitas."
        ),
        model=obter_modelo_llm(),
    )
    memoria_lp = MemoriaLongoPrazoSQLite(db_path=db_longo)
    customer_id = "7590-VHVEG"

    print("=== Demonstração Exercício 13 — Memória Persistente (Curto + Longo Prazo) ===")

    # Parte 1: Sessão 1 persistida em disco com SQLiteSession
    sessao_v1_exec1 = criar_sessao_sqlite("sessao_7590_dia1", db_path=db_sessoes)
    p1 = (
        f"Estou atendendo o cliente {customer_id} (contrato Month-to-month, fatura de US$ 89,50). "
        "Ele reclamou de quedas na fibra óptica e ameaçou cancelar. Posso oferecer desconto de 20% por 3 meses?"
    )
    r1 = await Runner.run(agente, p1, session=sessao_v1_exec1)
    memoria_lp.registrar_interacao(
        customer_id=customer_id,
        session_id="sessao_7590_dia1",
        pergunta=p1,
        resumo_resposta=str(r1.final_output)[:320],
        categoria_risco="alto",
        probabilidade_churn=0.72,
        topico="retencao",
    )
    sessao_v1_exec1.close()
    print("\n--- Sessão 1 / Processo 1 (salva em SQLiteSession e Memória de Longo Prazo) ---")
    print(f"Pergunta: {p1}")
    print(f"Resposta: {r1.final_output}")

    # Parte 2: Reidratação da mesma SQLiteSession em uma nova instância (simulando reinício do processo)
    sessao_v1_reidratada = criar_sessao_sqlite("sessao_7590_dia1", db_path=db_sessoes)
    itens_salvos = await sessao_v1_reidratada.get_items()
    p2 = "Se ele recusar essa oferta que você mencionou e cancelar hoje, paga alguma multa?"
    r2 = await Runner.run(agente, p2, session=sessao_v1_reidratada)
    sessao_v1_reidratada.close()
    print(f"\n--- Sessão 1 / Processo 2 (SQLiteSession reidratada com {len(itens_salvos)} itens do disco) ---")
    print(f"Pergunta: {p2}")
    print(f"Resposta: {r2.final_output}")

    # Parte 3: Nova sessão futura (session_id distinto) recuperando memória de longo prazo do cliente
    sessao_v2 = criar_sessao_sqlite("sessao_7590_dia15", db_path=db_sessoes)
    p3 = (
        f"O cliente {customer_id} voltou ao atendimento hoje perguntando sobre o status da retenção "
        "e se vale migrar para plano anual. O que já foi tratado com ele anteriormente e qual o próximo passo?"
    )
    contexto_recuperado = memoria_lp.formatar_contexto_memoria(customer_id, p3, limite=3)
    prompt_enriquecido = f"{contexto_recuperado}\n\nConsulta atual do operador: {p3}"
    r3 = await Runner.run(agente, prompt_enriquecido, session=sessao_v2)
    sessao_v2.close()

    print("\n--- Sessão 2 / Nova Sessão Futura (session_id='sessao_7590_dia15' + Memória de Longo Prazo) ---")
    print(contexto_recuperado)
    print(f"\nPergunta: {p3}")
    print(f"Resposta:\n{r3.final_output}")


if __name__ == "__main__":
    asyncio.run(demonstrar_memorias())
