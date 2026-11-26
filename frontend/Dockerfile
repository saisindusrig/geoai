FROM node:22-slim

ENV NODE_ENV=production \
    PORT=8080 \
    NEXT_PUBLIC_API_URL=https://struvocivil-api-agskpyxofa-el.a.run.app \
    NEXT_PUBLIC_AUTH_REQUIRE_JWT=true \
    NEXT_PUBLIC_SITE_URL=https://struvocivil-918c9.web.app

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN node scripts/copy-cesium.js && (npx next build || npx next build)

CMD ["sh", "-c", "npx next start -p ${PORT:-8080} -H 0.0.0.0"]
