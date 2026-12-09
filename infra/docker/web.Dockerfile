# syntax=docker/dockerfile:1.7
# Targets: runtime (static build on unprivileged nginx, default) and dev (node tooling for
# lint/typecheck/test with the source bind-mounted). In AWS the same `dist/` goes to S3 +
# CloudFront instead of nginx (master prompt section 3).

ARG NODE_IMAGE=node:24-alpine

FROM ${NODE_IMAGE} AS deps
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci

FROM deps AS build
COPY apps/web/ ./
# Baked in at build time (Vite inlines import.meta.env).
ARG VITE_API_BASE_URL=http://localhost:8000
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npm run build

FROM deps AS dev
# Source is bind-mounted over /web; node_modules stays from this image (anonymous volume).
# tsc writes its build info under node_modules/.tmp, so the node user must own it.
RUN chown -R node:node /web
USER node

FROM nginxinc/nginx-unprivileged:1.29-alpine AS runtime
COPY infra/docker/web-nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
