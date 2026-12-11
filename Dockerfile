FROM python:3.12-slim

# Install Node.js 20 and system libraries required by OpenCV / Ultralytics / OSMnx
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    libgl1 \
    libglib2.0-0 \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Node dependencies and build Vite frontend
COPY package.json package-lock.json* ./
RUN npm install --legacy-peer-deps && npm install --no-save --legacy-peer-deps react-is

COPY . .
ARG VITE_GOOGLE_MAPS_API_KEY=""
ENV VITE_GOOGLE_MAPS_API_KEY=$VITE_GOOGLE_MAPS_API_KEY
RUN npm run build

# Pre-create backend/.venv so server.ts skips runtime bootstrap
RUN python -m venv /app/backend/.venv \
    && /app/backend/.venv/bin/pip install --no-cache-dir --upgrade pip \
    && /app/backend/.venv/bin/pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && /app/backend/.venv/bin/pip install --no-cache-dir -r /app/requirements.txt

ENV NODE_ENV=production
ENV PORT=3000
EXPOSE 3000

CMD ["npx", "tsx", "server.ts"]
