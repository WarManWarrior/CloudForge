FROM python:3.12-slim
WORKDIR /app
COPY app.py /app/app.py
RUN mkdir -p /var/cache/app && chmod 777 /var/cache/app
USER root
EXPOSE 8000
CMD ["python", "/app/app.py"]
