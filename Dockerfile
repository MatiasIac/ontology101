FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --gid 10001 forma && useradd --uid 10001 --gid forma --no-create-home forma && mkdir /data && chown forma:forma /data
COPY server.py engine.py planner.py database.py library_data.py ./
COPY web ./web
USER forma
EXPOSE 8080
CMD ["python", "server.py"]
