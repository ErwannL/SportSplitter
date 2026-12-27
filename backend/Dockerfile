FROM python:3.12-slim
# un seul tas mémoire : le calcul rend ce qu'il n'utilise plus (380 -> 180 Mo avec 21 classes)
ENV MALLOC_ARENA_MAX=1 MALLOC_TRIM_THRESHOLD_=100000
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
