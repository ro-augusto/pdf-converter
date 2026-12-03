FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress libmagic1 fonts-liberation fonts-dejavu-core fonts-crosextra-carlito fonts-crosextra-caladea && rm -rf /var/lib/apt/lists/* 
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m converter && mkdir /data && chown converter:converter /data
COPY app.py converter.py ./
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000","--workers","1"]
