FROM node:22-alpine AS build
WORKDIR /ui
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Rewrites are baked in at build time, so the API address is a build argument.
ARG API_URL=http://api:8000
ENV API_URL=$API_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-alpine
WORKDIR /ui
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build /ui/package.json /ui/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY --from=build /ui/.next .next
COPY --from=build /ui/public public
COPY --from=build /ui/next.config.mjs ./
USER node
EXPOSE 3000
CMD ["npm", "start"]
