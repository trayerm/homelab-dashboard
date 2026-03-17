FROM python:3.12-alpine

# net-snmp-tools provides snmpget/snmpwalk for Synology NAS monitoring
# wget is used by the Docker health check
RUN apk add --no-cache net-snmp-tools wget

WORKDIR /app
COPY monitor.py .

EXPOSE 7888
CMD ["python3", "monitor.py"]
