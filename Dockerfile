FROM node:22-alpine AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm ci --no-audit
COPY web/ .
RUN npm run build && cp index.html style.css dist/
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 TIKTOKEN_CACHE_DIR=/app/model
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY weights.py .
RUN python weights.py
COPY *.py schema.sql ./
COPY --from=ui /ui/dist/ static/
USER 10001
CMD ["uvicorn","gateway:app","--host","0.0.0.0","--port","8000"]
