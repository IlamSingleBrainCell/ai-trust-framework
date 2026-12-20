FROM python:3.12-slim
WORKDIR /app
COPY aitrust/ aitrust/
COPY config/default.toml config/container.toml config/strict.toml config/ollama.toml config/knowledge.toml config/agents.toml config/
COPY knowledge/sample.json knowledge/evaluation.json knowledge/
COPY trust/ trust/
COPY workflows/support.toml workflows/
RUN mkdir runtime && chown 10001:10001 runtime
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "aitrust", "--config", "config/container.toml", "serve"]
