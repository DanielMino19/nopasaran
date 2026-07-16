FROM python:3.12-slim

# git para las actualizaciones, docker-cli para orquestar, iproute2/netplan para la red
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        iproute2 \
        docker.io \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY static ./static

EXPOSE 8088
CMD ["python", "app.py"]
