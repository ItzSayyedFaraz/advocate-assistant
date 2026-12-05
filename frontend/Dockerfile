# Targets (D-139):
#   dev  - Vite dev server (docker-compose.yml)
#   prod - Caddy serving the built app and proxying /api to Django (docker-compose.prod.yml)
FROM node:24-slim AS dev
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM dev AS build
RUN npm run build

FROM caddy:2-alpine AS prod
COPY --from=build /app/dist /srv/www
COPY deploy/Caddyfile /etc/caddy/Caddyfile
