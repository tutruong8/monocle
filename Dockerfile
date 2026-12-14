FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project   # packages only: Docker reuses this layer until uv.lock changes
COPY . .
RUN uv sync --frozen
CMD ["uv", "run", "fastapi", "run", "app/main.py", "--port", "8000"]