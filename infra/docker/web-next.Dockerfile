# syntax=docker/dockerfile:1.7
# web-next: the Vakta web app. Two images: runtime (static
# build on unprivileged nginx, default) and dev (node tooling with the source bind-mounted).

ARG NODE_IMAGE=node:24-alpine

FROM ${NODE_IMAGE} AS deps
WORKDIR /web
COPY apps/web-next/package.json apps/web-next/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci

FROM deps AS build
COPY apps/web-next/ ./
ARG VITE_API_BASE_URL=http://localhost:8000
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
# Firebase Authentication (web config: public values, they identify the Firebase project).
# All four set = Firebase sign-in; empty = vkata's own email + password login.
ARG VITE_FIREBASE_API_KEY=""
ARG VITE_FIREBASE_AUTH_DOMAIN=""
ARG VITE_FIREBASE_PROJECT_ID=""
ARG VITE_FIREBASE_APP_ID=""
ENV VITE_FIREBASE_API_KEY=${VITE_FIREBASE_API_KEY} \
    VITE_FIREBASE_AUTH_DOMAIN=${VITE_FIREBASE_AUTH_DOMAIN} \
    VITE_FIREBASE_PROJECT_ID=${VITE_FIREBASE_PROJECT_ID} \
    VITE_FIREBASE_APP_ID=${VITE_FIREBASE_APP_ID}
RUN npm run build && node scripts/csp.mjs dist /tmp/csp.inc.template

FROM deps AS dev
RUN chown -R node:node /web
USER node

FROM nginxinc/nginx-unprivileged:1.29-alpine AS runtime
COPY infra/docker/web-nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
# Security rules for the pages (Content-Security-Policy). nginx fills these two in when it starts.
# On a server set them to its own addresses, e.g.
#   CSP_VOICE=wss://voice.example.com   (same as BROWSER_VOICE_WS_URL)
#   CSP_FILES=https://s3.ap-south-1.amazonaws.com/my-bucket/   (where recordings are kept)
COPY --from=build /tmp/csp.inc.template /etc/nginx/templates/csp.inc.template
ENV NGINX_ENVSUBST_FILTER="^CSP_" \
    CSP_VOICE="ws://localhost:* ws://127.0.0.1:*" \
    CSP_FILES="http://localhost:* http://127.0.0.1:* https://*.amazonaws.com"
EXPOSE 8080
