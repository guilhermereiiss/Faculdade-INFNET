"""
Camada de Agente — Exercício 10: Saída estruturada em Pydantic e execução assíncrona.

Define o esquema Pydantic base (RespostaAgente), configura o Agent com output_type
e executa múltiplas solicitações concorrentes via Runner.run e asyncio.gather.
"""

import asyncio
import time

from agents import Agent, Runner, Session
from pydantic import BaseModel, Field, field_validator

from config_agente import (
    POLITICA_CANCELAMENTO_TELECONNECT,
    configurar_ambiente,
    obter_modelo_llm,
)

INSTRUCOES_ESTRUTURADO = f"""
Você é o agente de análise de retenção e política de cancelamento da TeleConnect.
Analise a solicitação do time de retenção e retorne SEMPRE a resposta no esquema
estruturado RespostaAgente.

{POLITICA_CANCELAMENTO_TELECONNECT}

Diretrizes para preenchimento dos campos:
- categoria_risco: classifique como "baixo", "medio", "alto" ou "nao_aplicavel"
  (use "nao_aplicavel" para dúvidas estritamente informativas sobre a política).
- recomendacao: ação objetiva e aplicável pelo operador de retenção respeitando
  a política oficial da TeleConnect.
- justificativa: explicação concisa relacionando os sinais do cliente e/ou as
  cláusulas aplicáveis da política.
- confianca: número decimal entre 0.0 e 1.0 refletindo a segurança da análise.
""".strip()


class RespostaAgente(BaseModel):
    """Esquema Pydantic base validado para consumo pelo painel interno de retenção."""

    categoria_risco: str = Field(
        description="Categoria de risco de churn: baixo, medio, alto ou nao_aplicavel."
    )
    recomendacao: str = Field(
        description="Ação prática recomendada para o operador do time de retenção."
    )
    justificativa: str = Field(
        description="Fundamentação técnica e de política para a recomendação."
    )
    confianca: float = Field(
        description="Grau de confiança da análise em escala decimal entre 0.0 e 1.0."
    )

    @field_validator("confianca")
    @classmethod
    def validar_confianca(cls, valor: float) -> float:
        if not 0.0 <= valor <= 1.0:
            raise ValueError("confianca deve estar no intervalo [0.0, 1.0]")
        return valor


def criar_agente_estruturado() -> Agent:
    """Cria o Agent configurado com saída estruturada Pydantic (RespostaAgente)."""
    return Agent(
        name="AgenteRetencaoEstruturadoTeleConnect",
        instructions=INSTRUCOES_ESTRUTURADO,
        output_type=RespostaAgente,
        model=obter_modelo_llm(),
    )


async def consultar_agente_async(
    agente: Agent,
    pergunta: str,
    session: Session | None = None,
) -> tuple[RespostaAgente, float]:
    """Executa o agente de forma assíncrona via Runner.run medindo a latência."""
    inicio = time.perf_counter()
    resultado = await Runner.run(agente, pergunta, session=session)
    duracao = time.perf_counter() - inicio
    return resultado.final_output, duracao


async def demonstrar_execucao_assincrona() -> None:
    """Dispara três consultas concorrentes com asyncio.gather e compara latências."""
    configurar_ambiente()
    agente = criar_agente_estruturado()

    perguntas = [
        (
            "Cliente em contrato Month-to-month há 2 meses com Fiber optic, pagando US$ 95/mês "
            "via Electronic check e sem TechSupport. Qual o risco e qual oferta podemos fazer?"
        ),
        (
            "Cliente em contrato Two year há 60 meses, pagando via débito automático no cartão, "
            "com OnlineSecurity e TechSupport ativos. Precisa de ação imediata de retenção?"
        ),
        (
            "Cliente com débitos pendentes quer cancelar o contrato mensal hoje. "
            "Os débitos bloqueiam o cancelamento segundo a política?"
        ),
    ]

    inicio_total = time.perf_counter()
    resultados = await asyncio.gather(
        *(consultar_agente_async(agente, p) for p in perguntas)
    )
    tempo_concorrente = time.perf_counter() - inicio_total
    tempo_sequencial_est = sum(duracao for _, duracao in resultados)

    print("=== Demonstração Exercício 10 — Saída Estruturada Pydantic + Execução Assíncrona ===")
    for idx, (pergunta, (resposta, duracao)) in enumerate(zip(perguntas, resultados), start=1):
        assert isinstance(resposta, RespostaAgente)
        print(f"\n--- Consulta {idx} ({duracao:.2f}s) ---")
        print(f"Pergunta:        {pergunta}")
        print(f"categoria_risco: {resposta.categoria_risco}")
        print(f"recomendacao:    {resposta.recomendacao}")
        print(f"justificativa:   {resposta.justificativa}")
        print(f"confianca:       {resposta.confianca:.2f}")

    reducao = ((tempo_sequencial_est - tempo_concorrente) / tempo_sequencial_est) * 100
    print("\n=== Desempenho Concorrente ===")
    print(f"Tempo total concorrente (asyncio.gather): {tempo_concorrente:.2f}s")
    print(f"Tempo sequencial estimado (soma):         {tempo_sequencial_est:.2f}s")
    print(f"Redução de latência:                      {reducao:.1f}%")


if __name__ == "__main__":
    asyncio.run(demonstrar_execucao_assincrona())
