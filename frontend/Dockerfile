# ==============================================================================
# ACET-CloudScale | React + Vite Frontend Multi-Stage Non-Root Dockerfile
# ==============================================================================
FROM node:22-alpine AS builder

WORKDIR /build

ARG VITE_API_BASE_URL=/api
ARG VITE_APP_TITLE="ACET-CloudScale | Campus Compute & Lab Portal"
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
ENV VITE_APP_TITLE=$VITE_APP_TITLE

COPY package.json ./
RUN npm install --no-audit --no-fund

COPY index.html vite.config.js ./
COPY src ./src

RUN npm run build

# ------------------------------------------------------------------------------
# Runtime Stage (Unprivileged Nginx on port 8080)
# ------------------------------------------------------------------------------
FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime

COPY --chown=nginx:nginx nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder --chown=nginx:nginx /build/dist /usr/share/nginx/html

USER nginx

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q --spider http://127.0.0.1:8080/healthz || exit 1
