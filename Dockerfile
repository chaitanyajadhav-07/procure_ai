FROM node:22-bookworm-slim AS frontend-builder

WORKDIR /build

# Install TrueForge CLI runtime in isolated /opt/trueforge prefix
RUN mkdir -p /opt/trueforge && \
    npm install --prefix /opt/trueforge --no-audit --no-fund @truefoundry/trueforge@0.188.0 && \
    npm cache clean --force

# Build React + TypeScript + Vite frontend bundle
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN cd frontend && npm ci
COPY frontend/ ./frontend/
RUN cd frontend && npm run build


FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

# Copy Node.js runtime + self-contained @truefoundry/trueforge@0.188.0
COPY --from=frontend-builder /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend-builder /opt/trueforge /opt/trueforge

# Install Python dependencies
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Copy ProcureAI source & synthetic seed data
COPY backend/ ./backend/
COPY mcp-server/ ./mcp-server/
COPY agents/ ./agents/
COPY data/ ./data/
COPY docs/ ./docs/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist
COPY start.sh ./start.sh

RUN mkdir -p /app/reports /app/data/quotations && \
    sed -i 's/\r$//' /app/start.sh && \
    chmod +x /app/start.sh

EXPOSE 8000

CMD ["/app/start.sh"]
