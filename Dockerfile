FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Moscow

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY config.json /app/config.json
COPY app /app/app

RUN mkdir -p /app/database /app/media/photos /app/media/videos /app/media/audio /app/media/documents /app/imports /app/backups \
    && chown -R 1026:100 /app

USER 1026:100

EXPOSE 8000

CMD ["python", "app/server.py"]
