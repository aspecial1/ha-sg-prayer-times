FROM ghcr.io/home-assistant/base:latest

RUN apk add --no-cache python3 py3-paho-mqtt

COPY app /app
COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
