"""
Camada de dados e modelo (Scikit-learn) — Pipeline de Churn da TeleConnect.

Responsável por carregar o dataset Telco Customer Churn, realizar a conversão
segura da coluna TotalCharges, dividir treino/teste de forma estratificada antes
de qualquer ajuste (fit), construir o ColumnTransformer + Pipeline com
LogisticRegression, otimizar hiperparâmetros via GridSearchCV e persistir o
modelo treinado em pipeline.joblib.
"""

from pathlib import Path

import joblib
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, roc_auc_score
from sklearn.model_selection import GridSearchCV, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

DIRETORIO_BASE = Path(__file__).resolve().parent
ARQUIVO_DADOS = DIRETORIO_BASE / "WA_Fn-UseC_-Telco-Customer-Churn.csv"
ARQUIVO_MODELO = DIRETORIO_BASE / "pipeline.joblib"

COLUNA_ID = "customerID"
COLUNA_ALVO = "Churn"
RANDOM_STATE = 42

COLUNAS_NUMERICAS = [
    "tenure",
    "MonthlyCharges",
    "TotalCharges",
]

COLUNAS_CATEGORICAS = [
    "gender",
    "SeniorCitizen",
    "Partner",
    "Dependents",
    "PhoneService",
    "MultipleLines",
    "InternetService",
    "OnlineSecurity",
    "OnlineBackup",
    "DeviceProtection",
    "TechSupport",
    "StreamingTV",
    "StreamingMovies",
    "Contract",
    "PaperlessBilling",
    "PaymentMethod",
]

TODAS_FEATURES = COLUNAS_NUMERICAS + COLUNAS_CATEGORICAS

GRADE_HIPERPARAMETROS = {
    "classificador__C": [0.001, 0.01, 0.1, 1.0, 10.0, 100.0],
    "classificador__solver": ["lbfgs", "liblinear"],
}


def carregar_e_preparar_dados(caminho: Path | str = ARQUIVO_DADOS) -> tuple[pd.DataFrame, pd.Series]:
    """Carrega o CSV da TeleConnect e aplica apenas conversões determinísticas por linha."""
    df = pd.read_csv(caminho)
    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce")
    y = (df[COLUNA_ALVO] == "Yes").astype(int)
    X = df[TODAS_FEATURES].copy()
    return X, y


def dividir_treino_teste(
    X: pd.DataFrame,
    y: pd.Series,
    test_size: float = 0.2,
    random_state: int = RANDOM_STATE,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    """Divide a base de forma estratificada preservando a taxa de churn."""
    return train_test_split(
        X,
        y,
        test_size=test_size,
        stratify=y,
        random_state=random_state,
    )


def construir_preprocessador() -> ColumnTransformer:
    """Constrói o ColumnTransformer heterogêneo sem vazamento entre treino e teste."""
    pipeline_numerico = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    pipeline_categorico = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("encoder", OneHotEncoder(handle_unknown="ignore")),
    ])
    return ColumnTransformer([
        ("numericas", pipeline_numerico, COLUNAS_NUMERICAS),
        ("categoricas", pipeline_categorico, COLUNAS_CATEGORICAS),
    ])


def construir_pipeline(random_state: int = RANDOM_STATE) -> Pipeline:
    """Combina o pré-processador heterogêneo com LogisticRegression em um Pipeline."""
    return Pipeline([
        ("preprocessador", construir_preprocessador()),
        ("classificador", LogisticRegression(max_iter=1000, random_state=random_state)),
    ])


def otimizar_pipeline(
    pipeline: Pipeline,
    X_train: pd.DataFrame,
    y_train: pd.Series,
    cv: int = 5,
) -> GridSearchCV:
    """Executa GridSearchCV com validação cruzada estratificada otimizando ROC-AUC."""
    busca = GridSearchCV(
        estimator=pipeline,
        param_grid=GRADE_HIPERPARAMETROS,
        cv=cv,
        scoring="roc_auc",
        n_jobs=-1,
        refit=True,
    )
    return busca.fit(X_train, y_train)


def treinar_e_salvar_pipeline(
    caminho_dados: Path | str = ARQUIVO_DADOS,
    caminho_modelo: Path | str = ARQUIVO_MODELO,
) -> tuple[Pipeline, GridSearchCV, dict[str, float]]:
    """Executa o fluxo completo de treino, validação e persistência do Pipeline."""
    X, y = carregar_e_preparar_dados(caminho_dados)
    X_train, X_test, y_train, y_test = dividir_treino_teste(X, y)

    pipeline_base = construir_pipeline()
    busca = otimizar_pipeline(pipeline_base, X_train, y_train)

    pipeline_final = clone(pipeline_base).set_params(**busca.best_params_)
    pipeline_final.fit(X_train, y_train)

    probabilidades = pipeline_final.predict_proba(X_test)[:, 1]
    previsoes = pipeline_final.predict(X_test)
    auc_teste = float(roc_auc_score(y_test, probabilidades))

    joblib.dump(pipeline_final, caminho_modelo)

    metricas = {
        "auc_cv": float(busca.best_score_),
        "auc_teste": auc_teste,
        "taxa_churn_treino": float(y_train.mean()),
        "taxa_churn_teste": float(y_test.mean()),
    }

    print(f"Melhores parâmetros (GridSearchCV, cv=5): {busca.best_params_}")
    print(f"ROC-AUC médio (CV=5): {busca.best_score_:.4f}")
    print(f"ROC-AUC no conjunto de teste: {auc_teste:.4f}")
    print("\nRelatório de classificação no teste (threshold = 0.50):")
    print(classification_report(y_test, previsoes, target_names=["Nao Churn", "Churn"], digits=4))
    print(f"Pipeline salvo em: {caminho_modelo}")

    return pipeline_final, busca, metricas


def main() -> None:
    treinar_e_salvar_pipeline()


if __name__ == "__main__":
    main()
