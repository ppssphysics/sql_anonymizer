# syntax=docker/dockerfile:1
# Reverse proxy in front of web and api. Runs as uid 101, listens on 8080.
FROM nginxinc/nginx-unprivileged:stable-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
COPY nginx.conf /etc/nginx/nginx.conf
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/api/healthz"]
# Skip the image's start-up scripts: they rewrite files under /etc/nginx (read-only here).
ENTRYPOINT []
CMD ["nginx", "-g", "daemon off;"]
