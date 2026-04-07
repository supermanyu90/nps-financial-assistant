FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /app/data /app/static
EXPOSE 8080
ENV PORT=8080 PYTHONUNBUFFERED=1
CMD ["python", "main.py"]
