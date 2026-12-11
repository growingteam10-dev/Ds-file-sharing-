
FROM python:3.10

WORKDIR /app

RUN pip install --no-cache-dir --upgrade pip setuptools \
    && pip install --no-cache-dir uv

COPY requirements.txt .
RUN uv pip install --system -r requirements.txt

COPY . .

CMD ["uv", "run", "--no-sync", "main.py"]
