# 从 frontend/ 构建静态站点。产物由 FastAPI 同源托管。
FROM node:22-alpine AS frontend
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM scratch
COPY --from=frontend /web/dist /dist

