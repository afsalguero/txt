# src/automl_update.py

from src.automl_dataset import build_dataset
from src.automl_train import train_automl

if __name__ == "__main__":
    # 1) Vuelve a generar el dataset con velas recientes
    build_dataset()

    # 2) Reentrena y guarda el mejor modelo en models/automl_model.pkl
    train_automl()

    print("[UPDATE] Dataset y modelo actualizados.")

