FROM python:3.11-slim

WORKDIR /app

# 先装依赖，改代码时不会重复装
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server ./server
COPY run.py .

# 云平台会自己塞一个 PORT 进来，run.py 会读它
ENV PORT=8000
EXPOSE 8000

CMD ["python", "run.py"]
