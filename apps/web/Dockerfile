FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
# Sitenin kökü derlemede gömülür (canonical, hreflang). İletişim ve yasal bilgiler content/legal.json'da
# (tek kaynak); scripts/check-legal.mjs boş/yer tutucu alanda derlemeyi durdurur.
ARG NEXT_PUBLIC_SITE_URL=""
ENV NEXT_PUBLIC_SITE_URL=$NEXT_PUBLIC_SITE_URL
# next.config rewrites derlemede sabitlenir: /api/* compose ağındaki api servisine (prod'da Caddy
# /api'yi doğrudan api'ye verir; bu, Caddy'siz çalışmada doğru yedek). Varsayılan localhost:8000
# kapsayıcı içinde yanlıştı.
ARG API_INTERNAL_URL=http://api:8000
ENV API_INTERNAL_URL=$API_INTERNAL_URL
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S app && adduser -S app -G app
COPY --from=build --chown=app:app /app/.next/standalone ./
COPY --from=build --chown=app:app /app/.next/static ./.next/static
COPY --from=build --chown=app:app /app/public ./public
USER app
EXPOSE 3000
CMD ["node", "server.js"]
