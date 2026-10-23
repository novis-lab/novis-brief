FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NOVIS_HOST=0.0.0.0 NOVIS_DATA_DIR=/app/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home novis
COPY app ./app
COPY static ./static
COPY run.py .
RUN mkdir -p /app/data && chown -R novis:novis /app
USER novis
EXPOSE 8877
CMD ["python", "run.py"]
