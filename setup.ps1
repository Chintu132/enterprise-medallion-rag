$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$Directories = @(
    "data/raw",
    "data/bronze",
    "data/silver",
    "data/gold",
    "dlq",
    "pipeline",
    "eval",
    "api",
    "ui"
)

foreach ($Directory in $Directories) {
    New-Item -ItemType Directory -Path $Directory -Force | Out-Null
}

$Requirements = @'
duckdb>=1.1.3,<2.0
pydantic>=2.10,<3.0
email-validator>=2.2,<3.0
PyMuPDF>=1.25,<2.0
qdrant-client>=1.12,<2.0
ragas>=0.2.10,<0.4.0
datasets>=3.2,<4.0
langchain-openai>=0.3,<1.0
openai>=1.58,<3.0
fastapi>=0.115,<1.0
streamlit>=1.41,<2.0
requests>=2.32,<3.0
reportlab>=4.2,<5.0
python-dotenv>=1.0,<2.0
uvicorn[standard]>=0.34,<1.0
'@
Set-Content -Path (Join-Path $ProjectRoot "requirements.txt") -Value $Requirements.Trim() -Encoding utf8

$EnvironmentExample = @'
# Copy this file to .env and set OPENAI_API_KEY for OpenAI answers and RAGAS evaluation.
OPENAI_API_KEY=
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_CHAT_MODEL=gpt-4o-mini
RAGAS_MODEL=gpt-4o-mini
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=enterprise_documents
QDRANT_LOCAL_PATH=data/qdrant_local
QDRANT_DENSE_DIMENSION=1536
OPENAI_INPUT_COST_PER_1M=0.15
OPENAI_OUTPUT_COST_PER_1M=0.60
OPENAI_EMBEDDING_COST_PER_1M=0.02
'@
Set-Content -Path (Join-Path $ProjectRoot ".env.example") -Value $EnvironmentExample.Trim() -Encoding utf8

$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($PythonLauncher) {
    & py -3 -m venv .venv
} else {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) {
        throw "Python 3.11 or newer was not found. Install Python from https://www.python.org/downloads/windows/ and select the option to add Python to PATH."
    }
    & python -m venv .venv
}

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $ProjectRoot "requirements.txt")

Write-Host "Setup complete. Project folder: $ProjectRoot"
Write-Host "Next: Copy-Item .env.example .env, edit .env, then run the commands in START_HERE_WINDOWS.txt."
