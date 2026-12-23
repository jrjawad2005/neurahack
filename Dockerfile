FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY intel ./intel
COPY app ./app
COPY scripts ./scripts
COPY data ./data
RUN useradd -m appuser && mkdir -p /srv/var && chown -R appuser /srv/var
USER appuser
# default: api; the intel service overrides the command in docker-compose.yml
CMD ["python", "-m", "app.main"]
