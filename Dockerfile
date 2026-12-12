FROM python:3.11-slim

WORKDIR /app
COPY . .
ENV PYTHONPATH=/app/src
ENV PYTHONDONTWRITEBYTECODE=1
EXPOSE 24632

CMD ["python", "-m", "frosttrace", "--db", "/tmp/frosttrace.sqlite3", "serve", "--host", "0.0.0.0", "--port", "24632"]
