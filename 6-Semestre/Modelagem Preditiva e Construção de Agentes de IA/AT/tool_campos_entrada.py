"""
Camada de Agente — Exercício 11: Ferramenta customizada com inputs tipados.

Define o conjunto mínimo de campos de entrada em Pydantic (EntradaPrevisaoChurn),
estende o esquema de saída do Exercício 10 com campos opcionais para previsão
(RespostaAgenteChurn) e implementa uma ferramenta simulada com @function_tool.
"""

import asyncio
import math
from typing import Literal

from agents import Agent, Runner, function_tool
from pydantic import BaseModel, Field

from config_agente import (
    POLITICA_CANCELAMENTO_TELECONNECT,
    configurar_ambiente,
    obter_modelo_llm,
)
from saida_estruturada_assincrona import RespostaAgente


class EntradaPrevisaoChurn(BaseModel):
    """Conjunto mínimo de 7 atributos de alto poder preditivo para estimar churn na TeleConnect."""

    tenure: int = Field(description="Tempo de relacionamento do cliente em meses (inteiro >= 0).")
    MonthlyCharges: float = Field(description="Valor da fatura mensal em dólares (ex.: 89.5).")
    Contract: Literal["Month-to-month", "One year", "Two year"] = Field(
        description="Tipo de contrato: 'Month-to-month', 'One year' ou 'Two year'."
    )
    InternetService: Literal["DSL", "Fiber optic", "No"] = Field(
        description="Tipo de internet: 'DSL', 'Fiber optic' ou 'No'."
    )
    PaymentMethod: Literal[
        "Electronic check",
        "Mailed check",
        "Bank transfer (automatic)",
        "Credit card (automatic)",
    ] = Field(description="Método de pagamento do cliente.")
    OnlineSecurity: Literal["Yes", "No", "No internet service"] = Field(
        description="Serviço de segurança online: 'Yes', 'No' ou 'No internet service'."
    )
    TechSupport: Literal["Yes", "No", "No internet service"] = Field(
        description="Serviço de suporte técnico: 'Yes', 'No' ou 'No internet service'."
    )


class RespostaAgenteChurn(RespostaAgente):
    """Extensão do esquema RespostaAgente (Ex. 10) com campos opcionais de previsão de churn."""

    probabilidade_churn: float | None = Field(
        default=None,
        description="Probabilidade de churn [0.0, 1.0] retornada pela ferramenta; null se a ferramenta não foi usada.",
    )
    classe_prevista: int | None = Field(
        default=None,
        description="Classe prevista (0 ou 1) retornada pela ferramenta; null se a ferramenta não foi usada.",
    )
    modelo_consultado: bool = Field(
        default=False,
        description="True quando a ferramenta de previsão foi consultada com sucesso; False caso contrário.",
    )


INSTRUCOES_COM_TOOL = f"""
Você é o agente de retenção da TeleConnect equipado com uma ferramenta de previsão de churn.

{POLITICA_CANCELAMENTO_TELECONNECT}

Regras de operação:
1. Quando o operador fornecer dados de um cliente e pedir avaliação de risco de churn, chame a
   ferramenta prever_churn_simulado com os atributos do cliente e preencha probabilidade_churn,
   classe_prevista e modelo_consultado=True com os valores exatos retornados.
2. Quando o operador fizer uma pergunta geral apenas sobre a Política de Cancelamento da TeleConnect
   (sem dados de um cliente para prever churn), NÃO chame a ferramenta, mantenha
   probabilidade_churn=None, classe_prevista=None, modelo_consultado=False e categoria_risco="nao_aplicavel".
   Nunca invente valores de previsão quando o modelo não for consultado.
3. Baseie suas recomendações de retenção nas regras oficiais (desconto de até 20% por 3 meses,
   migração de contrato, ciência de multas e prazo de arrependimento).
""".strip()


@function_tool
def prever_churn_simulado(dados: EntradaPrevisaoChurn) -> dict[str, object]:
    """Retorna uma previsão simulada de risco de churn a partir dos 7 atributos mínimos do cliente."""
    logit = -1.25 - 0.045 * dados.tenure + 0.022 * dados.MonthlyCharges

    if dados.Contract == "Month-to-month":
        logit += 0.95
    elif dados.Contract == "Two year":
        logit -= 1.15
    else:
        logit -= 0.45

    if dados.InternetService == "Fiber optic":
        logit += 0.65
    elif dados.InternetService == "No":
        logit -= 0.55

    if dados.PaymentMethod == "Electronic check":
        logit += 0.45
    if dados.OnlineSecurity == "Yes":
        logit -= 0.35
    if dados.TechSupport == "Yes":
        logit -= 0.35

    probabilidade = round(1.0 / (1.0 + math.exp(-logit)), 4)
    classe = 1 if probabilidade >= 0.5 else 0
    return {
        "probabilidade_churn": probabilidade,
        "classe_prevista": classe,
        "origem": "previsao_simulada_ex11",
    }


def criar_agente_com_tool_simulada() -> Agent:
    """Cria o Agent integrado à ferramenta simulada mantendo o esquema RespostaAgenteChurn."""
    return Agent(
        name="AgenteChurnToolSimuladaTeleConnect",
        instructions=INSTRUCOES_COM_TOOL,
        tools=[prever_churn_simulado],
        output_type=RespostaAgenteChurn,
        model=obter_modelo_llm(),
    )


async def demonstrar_tool_tipada() -> None:
    """Demonstra o agente atendendo tanto uma previsão de cliente quanto uma dúvida geral de política."""
    configurar_ambiente()
    agente = criar_agente_com_tool_simulada()

    pergunta_cliente = (
        "Avalie o risco de churn do cliente: tenure=3 meses, MonthlyCharges=94.50, "
        "Contract='Month-to-month', InternetService='Fiber optic', "
        "PaymentMethod='Electronic check', OnlineSecurity='No', TechSupport='No'."
    )
    pergunta_politica = (
        "Quais são os canais disponíveis para solicitar cancelamento e quando ele entra em vigor?"
    )

    print("=== Demonstração Exercício 11 — Ferramenta Tipada (@function_tool) + Campos Opcionais ===")
    for titulo, pergunta in [
        ("Caso 1 — Consulta de cliente (usa ferramenta)", pergunta_cliente),
        ("Caso 2 — Dúvida geral de política (não inventa previsão)", pergunta_politica),
    ]:
        resultado = await Runner.run(agente, pergunta)
        resposta: RespostaAgenteChurn = resultado.final_output
        assert isinstance(resposta, RespostaAgenteChurn)
        print(f"\n--- {titulo} ---")
        print(f"Pergunta:            {pergunta}")
        print(f"categoria_risco:     {resposta.categoria_risco}")
        print(f"modelo_consultado:   {resposta.modelo_consultado}")
        print(f"probabilidade_churn: {resposta.probabilidade_churn}")
        print(f"classe_prevista:     {resposta.classe_prevista}")
        print(f"recomendacao:        {resposta.recomendacao}")
        print(f"confianca:           {resposta.confianca:.2f}")


if __name__ == "__main__":
    asyncio.run(demonstrar_tool_tipada())
