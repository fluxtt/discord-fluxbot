FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY fluxbot.py utils.py ./
COPY cogs/ cogs/
CMD ["python", "-u", "fluxbot.py"]