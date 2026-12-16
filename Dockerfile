FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY . .
RUN mkdir -p data/objects data/db /jobs && chown -R 1000:1000 data /jobs
USER 1000:1000
CMD ["python", "-m", "backend", "web"]
