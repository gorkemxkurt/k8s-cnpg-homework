FROM python:3.12-slim
# pull in Debian security fixes for the base image (Trivy image scan)
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -u 10001 app
USER 10001
EXPOSE 8000
ENV PYTHONDONTWRITEBYTECODE=1
HEALTHCHECK NONE
CMD ["gunicorn", "-b", "0.0.0.0:8000", "-w", "2", "--worker-tmp-dir", "/tmp", "app:app"]
