# syntax=docker/dockerfile:1
FROM node:24-alpine AS dev

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]


FROM dev AS build

ARG SENTRY_DSN="" RELEASE=""
ENV VITE_SENTRY_DSN=$SENTRY_DSN VITE_RELEASE=$RELEASE
RUN npm run build


FROM caddy:2.11-alpine AS production

COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv/app
COPY --from=build /app/dist-booking /srv/booking
