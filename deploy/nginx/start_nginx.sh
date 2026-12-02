#!/bin/sh
set -eu

ENABLE_HTTPS="${ENABLE_HTTPS:-false}"
SERVER_NAME="${SERVER_NAME:-_}"
TLS_CERT_PATH="${TLS_CERT_PATH:-/etc/nginx/certs/fullchain.pem}"
TLS_KEY_PATH="${TLS_KEY_PATH:-/etc/nginx/certs/privkey.pem}"

if [ "$ENABLE_HTTPS" = "true" ]; then
    if [ -z "$TLS_CERT_PATH" ] || [ -z "$TLS_KEY_PATH" ]; then
        echo "ERROR: TLS_CERT_PATH and TLS_KEY_PATH must be set when ENABLE_HTTPS=true." >&2
        exit 1
    fi
    if [ ! -s "$TLS_CERT_PATH" ] || [ ! -s "$TLS_KEY_PATH" ]; then
        echo "ERROR: TLS certificate ($TLS_CERT_PATH) or key ($TLS_KEY_PATH) is missing or empty." >&2
        echo "Mount externally provisioned TLS certificates read-only into /etc/nginx/certs before starting HTTPS." >&2
        exit 1
    fi
    export SERVER_NAME TLS_CERT_PATH TLS_KEY_PATH
    envsubst '${SERVER_NAME} ${TLS_CERT_PATH} ${TLS_KEY_PATH}' \
        < /etc/nginx/rovana-https.conf.template \
        > /etc/nginx/nginx.conf
else
    cp /etc/nginx/rovana-http.conf /etc/nginx/nginx.conf
fi

nginx -t
exec nginx -g 'daemon off;'
