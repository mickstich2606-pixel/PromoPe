# ShelfGuard desk for Azure App Service. Model settings come from App Service
# application settings at run time, never from a baked-in .env.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 PORT=8000

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra openai

COPY . .
RUN uv run --no-sync python data/generate.py --seed 42 --out data/out \
 && uv run --no-sync python -m research.eval --data-dir data/out

EXPOSE 8000
CMD ["uv", "run", "--no-sync", "python", "demo/server.py", "--data-dir", "data/out"]
