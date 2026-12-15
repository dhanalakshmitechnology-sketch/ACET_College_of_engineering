# ==============================================================================
# ACET-CloudScale | Nginx Load Balancer Multi-Stage Hardened Dockerfile
# ==============================================================================
FROM nginx:1.27-alpine

RUN apk add --no-cache python3 \
    && mkdir -p /etc/nginx/conf.d /var/cache/nginx /var/log/nginx /tmp \
    && touch /tmp/nginx.pid /etc/nginx/conf.d/upstream_nodes.inc \
    && chown -R nginx:nginx /etc/nginx/conf.d /var/cache/nginx /var/log/nginx /tmp /etc/nginx/nginx.conf

COPY --chown=nginx:nginx nginx.conf /etc/nginx/nginx.conf
COPY --chown=nginx:nginx lb_controller.py /app/lb_controller.py

RUN chown -R nginx:nginx /app

USER nginx

EXPOSE 8080 9091

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9091/health', timeout=2)"

CMD ["python3", "/app/lb_controller.py"]
