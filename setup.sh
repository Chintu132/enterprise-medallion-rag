#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

mkdir -p data/raw data/bronze data/silver data/gold dlq pipeline eval api ui

cat > requirements.txt <<'REQ'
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
REQ

cat > .env.example <<'ENV'
# Copy to .env and fill in OPENAI_API_KEY to use OpenAI embeddings.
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
ENV

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

".venv/bin/python" -m pip install --upgrade pip
".venv/bin/python" -m pip install -r requirements.txt

printf 'Setup complete. Activate with: source .venv/bin/activate\n'
