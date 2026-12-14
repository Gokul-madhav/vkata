# syntax=docker/dockerfile:1.7
# web-next: the new Vakta web app (Phase 11). Same shape as web.Dockerfile: runtime (static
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
# Link back to the old app during the transition (Phase 15 removes it).
ARG VITE_OLD_APP_URL=http://localhost:5173
ENV VITE_OLD_APP_URL=${VITE_OLD_APP_URL}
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
RUN npm run build

FROM deps AS dev
RUN chown -R node:node /web
USER node

FROM nginxinc/nginx-unprivileged:1.29-alpine AS runtime
COPY infra/docker/web-nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
