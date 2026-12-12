"""
Camada de API HTTP (FastAPI) — Exercício 12 do Assessment TeleConnect.

Expõe o Pipeline treinado (pipeline.joblib) gerado no Exercício 3 por meio do
endpoint POST /predict, retornando a probabilidade de churn e a classe prevista.
"""

from functools import lru_cache
from typing import Literal

import joblib
import pandas as pd
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from pipeline_class_churn import ARQUIVO_MODELO, TODAS_FEATURES

THRESHOLD_RETENCAO_RECOMENDADO = 0.15

app = FastAPI(
    title="TeleConnect Churn Prediction API",
    description="API HTTP local que serve o Pipeline Scikit-learn (pipeline.joblib) de previsão de churn.",
    version="1.0.0",
)


class ClienteChurnRequest(BaseModel):
    """Contrato JSON de entrada do endpoint /predict.

    Exige os 7 atributos centrais definidos na ferramenta do agente (Exercício 11)
    e aceita opcionalmente os demais atributos do dataset Telco Customer Churn,
    preenchendo valores-padrão coerentes quando omitidos.
    """

    tenure: int = Field(..., ge=0, description="Tempo de relacionamento do cliente em meses.")
    MonthlyCharges: float = Field(..., ge=0.0, description="Valor mensal cobrado em US$.")
    Contract: Literal["Month-to-month", "One year", "Two year"] = Field(
        ..., description="Tipo de contrato vigente."
    )
    InternetService: Literal["DSL", "Fiber optic", "No"] = Field(
        ..., description="Serviço de internet contratado."
    )
    PaymentMethod: Literal[
        "Electronic check",
        "Mailed check",
        "Bank transfer (automatic)",
        "Credit card (automatic)",
    ] = Field(..., description="Método de pagamento utilizado.")
    OnlineSecurity: Literal["Yes", "No", "No internet service"] = Field(
        ..., description="Possui serviço de segurança online."
    )
    TechSupport: Literal["Yes", "No", "No internet service"] = Field(
        ..., description="Possui serviço de suporte técnico."
    )
    TotalCharges: float | None = Field(
        default=None,
        ge=0.0,
        description="Cobrança acumulada; se omitida, estimada como tenure * MonthlyCharges.",
    )
    gender: str = Field(default="Male")
    SeniorCitizen: int = Field(default=0, ge=0, le=1)
    Partner: str = Field(default="No")
    Dependents: str = Field(default="No")
    PhoneService: str = Field(default="Yes")
    MultipleLines: str = Field(default="No")
    OnlineBackup: str = Field(default="No")
    DeviceProtection: str = Field(default="No")
    StreamingTV: str = Field(default="No")
    StreamingMovies: str = Field(default="No")
    PaperlessBilling: str = Field(default="Yes")


class PrevisaoChurnResponse(BaseModel):
    probabilidade_churn: float = Field(..., description="Probabilidade prevista de churn [0.0, 1.0].")
    classe_prevista: int = Field(..., description="Classe prevista pelo Pipeline (0 = Não Churn, 1 = Churn).")
    alerta_retencao: bool = Field(
        ...,
        description="Indica se a probabilidade ultrapassa o threshold recomendado pelo custo 6:1 (0,15).",
    )
    threshold_retencao: float = Field(default=THRESHOLD_RETENCAO_RECOMENDADO)


@lru_cache(maxsize=1)
def carregar_pipeline():
    if not ARQUIVO_MODELO.is_file():
        raise FileNotFoundError(
            f"Modelo não encontrado em {ARQUIVO_MODELO}. Execute pipeline_class_churn.py primeiro."
        )
    return joblib.load(ARQUIVO_MODELO)


@app.get("/health")
def healthcheck() -> dict[str, object]:
    try:
        carregar_pipeline()
    except FileNotFoundError as erro:
        raise HTTPException(status_code=503, detail=str(erro)) from erro
    return {"status": "ok", "modelo": ARQUIVO_MODELO.name}


@app.post("/predict", response_model=PrevisaoChurnResponse)
def prever_churn(cliente: ClienteChurnRequest) -> PrevisaoChurnResponse:
    try:
        pipeline = carregar_pipeline()
    except FileNotFoundError as erro:
        raise HTTPException(status_code=503, detail=str(erro)) from erro

    registro = cliente.model_dump()
    if registro["TotalCharges"] is None:
        registro["TotalCharges"] = round(registro["tenure"] * registro["MonthlyCharges"], 2)

    df_entrada = pd.DataFrame([{col: registro[col] for col in TODAS_FEATURES}])
    probabilidade = float(pipeline.predict_proba(df_entrada)[0, 1])
    classe = int(pipeline.predict(df_entrada)[0])

    return PrevisaoChurnResponse(
        probabilidade_churn=round(probabilidade, 4),
        classe_prevista=classe,
        alerta_retencao=probabilidade >= THRESHOLD_RETENCAO_RECOMENDADO,
    )


def main() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
