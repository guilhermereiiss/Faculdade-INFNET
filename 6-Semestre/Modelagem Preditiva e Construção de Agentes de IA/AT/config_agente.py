"""
Camada de Agente — Exercício 9: Ambiente seguro do SDK, primeiro Agent e Session.

Configura credenciais via .env (python-dotenv), define a Política de Cancelamento
da TeleConnect e demonstra continuidade conversacional de curto prazo usando
SQLiteSession do OpenAI Agents SDK.
"""

import os
from pathlib import Path

from agents import (
    Agent,
    Runner,
    SQLiteSession,
    set_default_openai_api,
    set_tracing_disabled,
)
from dotenv import load_dotenv

DIRETORIO_BASE = Path(__file__).resolve().parent
PLACEHOLDER_CHAVE = "sk-proj-substitua-pela-sua-chave-aqui"

POLITICA_CANCELAMENTO_TELECONNECT = """
Política Oficial de Cancelamento da TeleConnect:
1. Canais: o cancelamento pode ser pedido pelo app, pelo site ou pela central de atendimento.
   O cliente recebe um protocolo na hora.
2. Contrato mensal (Month-to-month): pode ser cancelado a qualquer momento, sem multa.
3. Contratos anual (One year) e bienal (Two year): o cancelamento antes do fim do prazo gera
   multa de 20% sobre o valor das mensalidades restantes.
4. Arrependimento: quem cancelar em até 7 dias após a contratação não paga multa, seja qual for
   o tipo de contrato.
5. Vigência e cobrança: o cancelamento vale no fim do ciclo de faturamento em curso. Não há
   reembolso proporcional da mensalidade vigente, e o débito automático é encerrado junto com o contrato.
6. Retenção: antes de concluir o pedido, o atendente pode oferecer desconto de até 20% por 3 meses
   ou a migração para outro tipo de contrato. O cliente não é obrigado a aceitar.
7. Débitos pendentes: não impedem o cancelamento, mas continuam devidos.
""".strip()

INSTRUCOES_POLITICA = f"""
Você é o assistente virtual oficial de política de cancelamento da operadora TeleConnect.
Responda em português, de forma clara, objetiva e cordial, utilizando EXCLUSIVAMENTE
as regras oficiais abaixo.

{POLITICA_CANCELAMENTO_TELECONNECT}

Regra obrigatória de escopo:
- Se a pergunta tratar de um assunto não coberto pela política acima (por exemplo, seguro de
  aparelho, portabilidade numérica ou cobertura internacional), informe explicitamente que
  a Política de Cancelamento da TeleConnect não cobre essa questão. Nunca invente regras.
""".strip()


def configurar_ambiente(caminho_env: Path | None = None) -> None:
    """Carrega variáveis de ambiente via .env sem expor credenciais no código."""
    arquivo_env = caminho_env or (DIRETORIO_BASE / ".env")
    load_dotenv(dotenv_path=arquivo_env)

    chave = os.getenv("OPENAI_API_KEY", "").strip()
    if not chave or chave == PLACEHOLDER_CHAVE:
        raise EnvironmentError(
            "Variável OPENAI_API_KEY ausente ou com valor de exemplo. "
            "Configure o arquivo .env com base em .env.example."
        )

    if os.getenv("OPENAI_BASE_URL"):
        set_default_openai_api("chat_completions")
        set_tracing_disabled(True)


def obter_modelo_llm() -> str | None:
    """Retorna o modelo configurado em OPENAI_DEFAULT_MODEL ou None para padrão do SDK."""
    modelo = os.getenv("OPENAI_DEFAULT_MODEL", "").strip()
    return modelo or None


def criar_agente_politica() -> Agent:
    """Cria o primeiro Agent funcional dedicado à política de cancelamento TeleConnect."""
    return Agent(
        name="AssistentePoliticaTeleConnect",
        instructions=INSTRUCOES_POLITICA,
        model=obter_modelo_llm(),
    )


def demonstrar_agente_com_sessao() -> None:
    """Executa uma conversa em 3 turnos com memória de curto prazo via SQLiteSession."""
    configurar_ambiente()
    agente = criar_agente_politica()
    sessao = SQLiteSession(session_id="sessao_curto_prazo_ex9")

    perguntas = [
        (
            "Tenho um contrato bienal (Two year) de R$ 100 por mês e já cumpri 6 meses. "
            "Se eu cancelar hoje pelo aplicativo, pago multa? Quanto seria?"
        ),
        (
            "E se em vez de 6 meses cumpridos eu já tivesse cumprido 14 meses "
            "naquele mesmo contrato que te informei? Qual seria o novo valor da multa? "
            "E se eu tivesse contratado há apenas 5 dias?"
        ),
        (
            "A TeleConnect oferece seguro contra roubo ou perda de celular "
            "para clientes do plano bienal?"
        ),
    ]

    print("=== Demonstração Exercício 9 — Agente de Política + Session (memória de curto prazo) ===")
    for turno, pergunta in enumerate(perguntas, start=1):
        resultado = Runner.run_sync(agente, pergunta, session=sessao)
        print(f"\n--- Turno {turno} ---")
        print(f"Pergunta: {pergunta}")
        print(f"Resposta:\n{resultado.final_output}")


if __name__ == "__main__":
    demonstrar_agente_com_sessao()
