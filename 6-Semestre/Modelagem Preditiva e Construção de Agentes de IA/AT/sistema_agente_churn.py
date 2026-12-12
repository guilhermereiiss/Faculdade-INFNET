"""
Sistema Ponta a Ponta — Exercício 14: Agente de Decisão de Churn da TeleConnect.

Integra por importação (sem duplicação de código) as três camadas da solução:
1. Camada de modelo: pipeline.joblib (pipeline_class_churn.py);
2. Camada de serviço HTTP: api_http.py (POST /predict);
3. Camada de agente: config_agente.py, saida_estruturada_assincrona.py,
   tool_campos_entrada.py, agente_api.py e memoria.py.

Inclui tratamento explícito e auditável para indisponibilidade da API HTTP.
"""

import asyncio
import os
import time
from pathlib import Path

from agents import Agent, ModelSettings, Runner

from agente_api import INSTRUCOES_AGENTE_API, URL_API_PADRAO, criar_ferramenta_api_churn
from config_agente import DIRETORIO_BASE, configurar_ambiente, obter_modelo_llm
from memoria import MemoriaLongoPrazoSQLite, criar_sessao_sqlite
from pipeline_class_churn import ARQUIVO_MODELO
from tool_campos_entrada import RespostaAgenteChurn


class SistemaAgenteChurn:
    """Orquestrador ponta a ponta que integra API de churn, saída estruturada, async e memórias."""

    def __init__(
        self,
        url_api: str | None = None,
        db_sessoes: Path | str = DIRETORIO_BASE / "sistema_sessoes.db",
        db_longo_prazo: Path | str = DIRETORIO_BASE / "sistema_memoria_longo_prazo.db",
    ) -> None:
        self.url_api = url_api or os.getenv("CHURN_API_URL", URL_API_PADRAO)
        self.db_sessoes = Path(db_sessoes)
        self.db_longo_prazo = Path(db_longo_prazo)
        self.memoria_longo_prazo = MemoriaLongoPrazoSQLite(db_path=self.db_longo_prazo)
        self.chamadas_api: list[int] = []
        self.agente = self._construir_agente()

    def _construir_agente(self) -> Agent:
        ferramenta = criar_ferramenta_api_churn(
            url_base=self.url_api,
            contador_chamadas=self.chamadas_api,
        )
        return Agent(
            name="SistemaAgenteChurnTeleConnect",
            instructions=(
                f"{INSTRUCOES_AGENTE_API}\n\n"
                "5. Quando houver um bloco '[Memória de longo prazo recuperada...]' na mensagem, "
                "considere e referencie explicitamente o histórico anterior do cliente em sua "
                "justificativa e recomendação."
            ),
            tools=[ferramenta],
            output_type=RespostaAgenteChurn,
            model=obter_modelo_llm(),
            model_settings=ModelSettings(tool_choice="auto"),
            reset_tool_choice=True,
            tool_use_behavior="run_llm_again",
        )

    async def consultar(
        self,
        pergunta: str,
        session_id: str,
        customer_id: str | None = None,
    ) -> tuple[RespostaAgenteChurn, float]:
        """Executa uma consulta assíncrona com memória persistente e proteção contra falha da API."""
        sessao = criar_sessao_sqlite(session_id=session_id, db_path=self.db_sessoes)
        prompt = pergunta

        if customer_id:
            contexto_lp = self.memoria_longo_prazo.formatar_contexto_memoria(
                customer_id=customer_id,
                consulta_atual=pergunta,
                limite=3,
            )
            if contexto_lp:
                prompt = f"{contexto_lp}\n\nConsulta atual do operador: {pergunta}"

        inicio = time.perf_counter()
        try:
            resultado = await Runner.run(self.agente, prompt, session=sessao, max_turns=4)
            resposta: RespostaAgenteChurn = resultado.final_output
        except Exception as erro:
            resposta = RespostaAgenteChurn(
                categoria_risco="indisponivel",
                recomendacao=(
                    "Não presumir baixo risco. Aplicar atendimento preventivo conforme a Política "
                    "da TeleConnect (escuta ativa e, se houver intenção de cancelamento, oferta "
                    "de até 20% por 3 meses ou migração de contrato) e repetir a consulta após "
                    "estabilização do serviço."
                ),
                justificativa=(
                    f"Falha controlada durante a execução do agente ({type(erro).__name__}). "
                    "Nenhuma previsão numérica foi estimada para evitar decisão sem respaldo."
                ),
                confianca=0.0,
                probabilidade_churn=None,
                classe_prevista=None,
                modelo_consultado=False,
            )
        finally:
            sessao.close()

        duracao = time.perf_counter() - inicio

        if customer_id:
            self.memoria_longo_prazo.registrar_interacao(
                customer_id=customer_id,
                session_id=session_id,
                pergunta=pergunta,
                resumo_resposta=f"[{resposta.categoria_risco}] {resposta.recomendacao}",
                categoria_risco=resposta.categoria_risco,
                probabilidade_churn=resposta.probabilidade_churn,
            )

        return resposta, duracao


async def executar_demonstracao_completa() -> None:
    """Executa cenários ponta a ponta: API online, concorrência + memória e API indisponível."""
    configurar_ambiente()
    assert ARQUIVO_MODELO.is_file(), f"Pipeline ausente: {ARQUIVO_MODELO}"

    db_sessoes = DIRETORIO_BASE / "demo_ex14_sessoes.db"
    db_longo = DIRETORIO_BASE / "demo_ex14_longo_prazo.db"
    for arq in (db_sessoes, db_longo):
        if arq.exists():
            arq.unlink()

    sistema_online = SistemaAgenteChurn(
        url_api=os.getenv("CHURN_API_URL", URL_API_PADRAO),
        db_sessoes=db_sessoes,
        db_longo_prazo=db_longo,
    )

    print("=== Demonstração Exercício 14 — Sistema Agente de Churn Ponta a Ponta ===")

    # Cenário 1: Consulta real com API online (cliente alto risco)
    p1 = (
        "Avalie o cliente CLI-9237: tenure=2 meses, MonthlyCharges=85.50, "
        "Contract='Month-to-month', InternetService='Fiber optic', "
        "PaymentMethod='Electronic check', OnlineSecurity='No', TechSupport='No'. "
        "Qual é o risco real pelo modelo e que ação devemos aplicar?"
    )
    r1, t1 = await sistema_online.consultar(p1, session_id="apresentacao_s1", customer_id="CLI-9237")
    print(f"\n--- Cenário 1: API ONLINE — Cliente CLI-9237 ({t1:.2f}s) ---")
    print(r1.model_dump_json(indent=2))

    # Cenário 2: Execução concorrente (nova sessão com memória de longo prazo + política geral)
    p2_memoria = (
        "O cliente CLI-9237 retornou hoje sem aceitar o desconto inicial e quer saber se "
        "paga multa ao cancelar. Considerando o que já avaliamos dele antes, o que recomendar?"
    )
    p3_politica = (
        "Se um cliente em contrato anual (One year) cancelar no 5º dia após a contratação, "
        "há incidência de multa?"
    )
    t_conc_ini = time.perf_counter()
    (r2, t2), (r3, t3) = await asyncio.gather(
        sistema_online.consultar(p2_memoria, session_id="apresentacao_s2", customer_id="CLI-9237"),
        sistema_online.consultar(p3_politica, session_id="apresentacao_politica"),
    )
    t_conc_total = time.perf_counter() - t_conc_ini

    print(f"\n--- Cenário 2A: Nova Sessão + Memória de Longo Prazo CLI-9237 ({t2:.2f}s) ---")
    print(r2.model_dump_json(indent=2))
    print(f"\n--- Cenário 2B: Pergunta Geral de Política sem inventar previsão ({t3:.2f}s) ---")
    print(r3.model_dump_json(indent=2))
    print(f"Tempo concorrente (Cenários 2A + 2B): {t_conc_total:.2f}s vs. {t2 + t3:.2f}s sequencial estimado")

    # Cenário 3: API INDISPONÍVEL (porta offline simulando queda do serviço na apresentação)
    sistema_offline = SistemaAgenteChurn(
        url_api="http://127.0.0.1:8999",
        db_sessoes=db_sessoes,
        db_longo_prazo=db_longo,
    )
    p4_offline = (
        "Consulte o modelo de churn para o cliente CLI-5501: tenure=4 meses, MonthlyCharges=79.90, "
        "Contract='Month-to-month', InternetService='Fiber optic', "
        "PaymentMethod='Electronic check', OnlineSecurity='No', TechSupport='No'."
    )
    r4, t4 = await sistema_offline.consultar(p4_offline, session_id="apresentacao_offline", customer_id="CLI-5501")
    print(f"\n--- Cenário 3: API INDISPONÍVEL — Degradação Controlada ({t4:.2f}s) ---")
    print(r4.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(executar_demonstracao_completa())
