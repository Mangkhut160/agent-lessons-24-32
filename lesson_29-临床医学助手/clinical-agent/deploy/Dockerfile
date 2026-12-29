FROM python:3.11-slim

WORKDIR /app

ARG INSTALL_EXTRAS=

COPY pyproject.toml README.md ./
COPY src ./src
RUN if [ -n "$INSTALL_EXTRAS" ]; then \
      python -m pip install --no-cache-dir ".[$INSTALL_EXTRAS]"; \
    else \
      python -m pip install --no-cache-dir .; \
    fi

EXPOSE 8000 8501

CMD ["clinical-agent", "serve", "--host", "0.0.0.0", "--port", "8000"]
