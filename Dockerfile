FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
COPY src/ /app/src/
EXPOSE 22891
CMD ["python", "-m", "lagfolio", "--db", "/var/lib/lagfolio/trace.sqlite3", "serve", "--host", "0.0.0.0", "--port", "22891"]
