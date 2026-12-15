"""
Camada de Agente — Exercício 12: Integração HTTP real via requests e controle de tool_choice/tool_use_behavior.

Reescreve a ferramenta do Exercício 11 para consultar a API local (api_http.py)
via biblioteca requests com tratamento robusto de falhas, configura tool_choice
e tool_use_behavior e compara a configuração adequada com configurações inadequadas.
"""

import asyncio
import os

import requests
from agents import Agent, ModelSettings, Runner, function_tool

from config_agente import (
    POLITICA_CANCELAMENTO_TELECONNECT,
    configurar_ambiente,
    obter_modelo_llm,
)
from tool_campos_entrada import EntradaPrevisaoChurn, RespostaAgenteChurn

URL_API_PADRAO = "http://127.0.0.1:8000"

INSTRUCOES_AGENTE_API = f"""
Você é o agente especialista de retenção da TeleConnect integrado à API real de previsão de churn.

{POLITICA_CANCELAMENTO_TELECONNECT}

Regras obrigatórias:
1. Para perguntas sobre risco de churn de um cliente com atributos fornecidos, consulte a ferramenta
   consultar_api_churn UMA ÚNICA VEZ e utilize exatamente os números retornados (probabilidade_churn
   e classe_prevista) na resposta estruturada RespostaAgenteChurn.
2. Referência de risco operacional da TeleConnect (cenário de custo 6:1):
   - probabilidade >= 0.45: risco "alto" (ação imediata com desconto até 20% por 3 meses ou revisão).
   - 0.15 <= probabilidade < 0.45: risco "medio" (contato preventivo e oferta de migração de contrato/benefícios).
   - probabilidade < 0.15: risco "baixo" (manter relacionamento padrão, evitando descontos desnecessários).
3. Se a ferramenta retornar disponivel=False (API offline ou erro HTTP), NÃO invente probabilidade:
   preencha modelo_consultado=False, probabilidade_churn=None, classe_prevista=None,
   categoria_risco="indisponivel", confianca=0.0, explique claramente na justificativa que o serviço
   preditivo está indisponível e oriente o operador com protocolo de contingência seguro.
4. Para dúvidas puramente sobre a Política de Cancelamento (sem perfil completo de um cliente
   para avaliação de churn), NÃO chame a ferramenta consultar_api_churn e nunca invente atributos
   ou previsão: defina modelo_consultado=False, probabilidade_churn=None, classe_prevista=None e
   categoria_risco="nao_aplicavel".
""".strip()


def criar_ferramenta_api_churn(
    url_base: str | None = None,
    timeout_segundos: float = 5.0,
    contador_chamadas: list[int] | None = None,
):
    """Cria a ferramenta @function_tool que consulta /predict via HTTP (requests) com tratamento de erro."""
    endpoint = f"{(url_base or os.getenv('CHURN_API_URL', URL_API_PADRAO)).rstrip('/')}/predict"

    @function_tool
    def consultar_api_churn(dados: EntradaPrevisaoChurn) -> dict[str, object]:
        """Consulta a API HTTP local (/predict) do Pipeline de churn treinado e retorna probabilidade e classe."""
        if contador_chamadas is not None:
            contador_chamadas.append(1)

        payload = dados.model_dump()
        try:
            resposta = requests.post(endpoint, json=payload, timeout=timeout_segundos)
            resposta.raise_for_status()
            corpo = resposta.json()
            return {
                "disponivel": True,
                "status_http": resposta.status_code,
                "probabilidade_churn": corpo["probabilidade_churn"],
                "classe_prevista": corpo["classe_prevista"],
                "alerta_retencao": corpo.get("alerta_retencao"),
            }
        except requests.exceptions.ConnectionError:
            return {
                "disponivel": False,
                "erro": f"Não foi possível conectar à API de churn em {endpoint} (serviço indisponível).",
                "probabilidade_churn": None,
                "classe_prevista": None,
            }
        except requests.exceptions.Timeout:
            return {
                "disponivel": False,
                "erro": f"Tempo limite excedido ({timeout_segundos}s) ao consultar {endpoint}.",
                "probabilidade_churn": None,
                "classe_prevista": None,
            }
        except requests.exceptions.HTTPError as erro:
            status = erro.response.status_code if erro.response is not None else "desconhecido"
            return {
                "disponivel": False,
                "erro": f"A API de churn retornou erro HTTP {status}.",
                "probabilidade_churn": None,
                "classe_prevista": None,
            }
        except (requests.exceptions.RequestException, ValueError, KeyError) as erro:
            return {
                "disponivel": False,
                "erro": f"Falha ao interpretar resposta da API de churn: {erro}",
                "probabilidade_churn": None,
                "classe_prevista": None,
            }

    return consultar_api_churn


def criar_agente_api(
    url_base: str | None = None,
    tool_choice: str = "auto",
    reset_tool_choice: bool = True,
    tool_use_behavior: str = "run_llm_again",
    contador_chamadas: list[int] | None = None,
    nome: str = "AgenteChurnAPITeleConnect",
) -> Agent:
    """Instancia o Agent conectado à API HTTP com controle explícito de tool_choice e tool_use_behavior."""
    ferramenta = criar_ferramenta_api_churn(
        url_base=url_base,
        contador_chamadas=contador_chamadas,
    )
    return Agent(
        name=nome,
        instructions=INSTRUCOES_AGENTE_API,
        tools=[ferramenta],
        output_type=RespostaAgenteChurn,
        model=obter_modelo_llm(),
        model_settings=ModelSettings(tool_choice=tool_choice),
        reset_tool_choice=reset_tool_choice,
        tool_use_behavior=tool_use_behavior,
    )


async def demonstrar_comparacao_configuracoes() -> None:
    """Compara a configuração adequada contra configurações inadequadas de controle de tool."""
    configurar_ambiente()
    pergunta = (
        "Analise o risco de churn deste cliente real da base: tenure=2 meses, "
        "MonthlyCharges=85.50, Contract='Month-to-month', InternetService='Fiber optic', "
        "PaymentMethod='Electronic check', OnlineSecurity='No', TechSupport='No'."
    )

    print("=== Demonstração Exercício 12 — API HTTP Real + Comparação tool_choice / tool_use_behavior ===")

    # 1. Configuração adequada: tool_choice="auto" + reset_tool_choice=True + run_llm_again
    chamadas_ok: list[int] = []
    agente_ok = criar_agente_api(
        tool_choice="auto",
        reset_tool_choice=True,
        tool_use_behavior="run_llm_again",
        contador_chamadas=chamadas_ok,
        nome="AgenteConfiguracaoAdequada",
    )
    res_ok = await Runner.run(agente_ok, pergunta, max_turns=3)
    saida_ok: RespostaAgenteChurn = res_ok.final_output
    print(
        "\n--- 1. Configuração ADEQUADA "
        "(tool_choice='auto', reset_tool_choice=True, tool_use_behavior='run_llm_again') ---"
    )
    print(f"Chamadas HTTP ao /predict: {len(chamadas_ok)}")
    print(f"Tipo retornado:            {type(saida_ok).__name__}")
    print(f"probabilidade_churn:       {saida_ok.probabilidade_churn}")
    print(f"classe_prevista:           {saida_ok.classe_prevista}")
    print(f"categoria_risco:           {saida_ok.categoria_risco}")
    print(f"modelo_consultado:         {saida_ok.modelo_consultado}")
    print(f"recomendacao:              {saida_ok.recomendacao}")

    # 2. Configuração inadequada A: tool_choice="none" (impede o agente de consultar a API real)
    chamadas_none: list[int] = []
    agente_none = criar_agente_api(
        tool_choice="none",
        reset_tool_choice=True,
        tool_use_behavior="run_llm_again",
        contador_chamadas=chamadas_none,
        nome="AgenteConfiguracaoInadequadaNone",
    )
    res_none = await Runner.run(agente_none, pergunta, max_turns=3)
    saida_none: RespostaAgenteChurn = res_none.final_output
    print("\n--- 2. Configuração INADEQUADA A (tool_choice='none') ---")
    print(f"Chamadas HTTP ao /predict: {len(chamadas_none)} (modelo real ignorado)")
    print(f"modelo_consultado:         {saida_none.modelo_consultado}")
    print(f"probabilidade_churn:       {saida_none.probabilidade_churn}")
    print(f"categoria_risco:           {saida_none.categoria_risco}")

    # 3. Configuração inadequada B: tool_use_behavior="stop_on_first_tool" (bypassa síntese e schema Pydantic)
    chamadas_stop: list[int] = []
    agente_stop = criar_agente_api(
        tool_choice="auto",
        reset_tool_choice=True,
        tool_use_behavior="stop_on_first_tool",
        contador_chamadas=chamadas_stop,
        nome="AgenteConfiguracaoInadequadaStop",
    )
    print("\n--- 3. Configuração INADEQUADA B (tool_use_behavior='stop_on_first_tool') ---")
    try:
        res_stop = await Runner.run(agente_stop, pergunta, max_turns=3)
        print(f"Chamadas HTTP ao /predict: {len(chamadas_stop)}")
        print(f"Tipo retornado:            {type(res_stop.final_output).__name__} (esperado: RespostaAgenteChurn)")
        print(f"Saída bruta sem síntese:   {res_stop.final_output}")
    except Exception as erro:
        print(f"Chamadas HTTP ao /predict: {len(chamadas_stop)}")
        print(f"Falha de contrato:         {type(erro).__name__}: {erro}")

    # 4. Demonstração do tratamento de erro quando a API HTTP está indisponível (sem exceção não tratada)
    chamadas_err: list[int] = []
    agente_err = criar_agente_api(
        url_base="http://127.0.0.1:8999",
        tool_choice="auto",
        reset_tool_choice=True,
        tool_use_behavior="run_llm_again",
        contador_chamadas=chamadas_err,
        nome="AgenteTratamentoErroAPI",
    )
    res_err = await Runner.run(agente_err, pergunta, max_turns=3)
    saida_err: RespostaAgenteChurn = res_err.final_output
    print("\n--- 4. Tratamento de erro HTTP (API offline em 127.0.0.1:8999, sem exceção não tratada) ---")
    print(f"Tentativas HTTP:           {len(chamadas_err)}")
    print(f"categoria_risco:           {saida_err.categoria_risco}")
    print(f"modelo_consultado:         {saida_err.modelo_consultado}")
    print(f"probabilidade_churn:       {saida_err.probabilidade_churn}")
    print(f"recomendacao:              {saida_err.recomendacao}")


if __name__ == "__main__":
    asyncio.run(demonstrar_comparacao_configuracoes())
