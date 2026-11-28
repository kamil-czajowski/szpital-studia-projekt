# Minimalny kontener z tcpdump. Działa we wspólnej przestrzeni sieciowej z brokerem
# (network_mode: service:emqx), więc widzi cały ruch MQTT docierający do EMQX.
FROM alpine:3.20
RUN apk add --no-cache tcpdump
CMD ["sleep", "infinity"]
