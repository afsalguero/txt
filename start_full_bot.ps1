# cd "C:\onedriveFS\OneDrive - EXPERIENCIA INMOBILIARIA TOTAL SA DE CV\Documents\Farid\BootIA"
# .\start_full_bot.ps1

# start_full_bot.ps1
# 1) Ir a la carpeta del proyecto
Set-Location "C:\onedriveFS\OneDrive - EXPERIENCIA INMOBILIARIA TOTAL SA DE CV\Documents\Farid\BootIA"

# 2) Activar el entorno virtual
. ".\.venv\Scripts\Activate.ps1"

# 3) Actualizar dataset + modelo (equivale a data + train)
python -m src.automl_update

# 4) Opcional: ver ranking del modelo (puedes comentar esta línea si no lo quieres)
python -m src.automl_trader

# 5) Lanzar el bot principal (esto ya se queda corriendo hasta que lo detengas)
python -m src.run_bot


