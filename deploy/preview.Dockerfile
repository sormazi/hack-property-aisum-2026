FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt requirements-neural.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements-neural.txt
COPY . .
ENV PYTHONUNBUFFERED=1
CMD ["sh", "-c", "exec uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
