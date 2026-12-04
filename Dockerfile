FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-por libreoffice-writer fonts-liberation fonts-crosextra-carlito fonts-urw-base35 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY static ./static
RUN python prepare_login_art.py --output static/auth-landscape-v373.webp
COPY data ./data
RUN useradd --create-home --uid 10001 solarviewer
USER solarviewer
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=3).read()"
EXPOSE 8000
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8000","--proxy-headers"]
