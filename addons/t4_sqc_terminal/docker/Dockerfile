# 1. Base image Python 3.10-slim
FROM python:3.10-slim

# 2. Đặt thư mục làm việc bên trong Container
WORKDIR /app

# 3. Copy requirements.txt từ thư mục gốc dự án vào Container
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copy thư mục virtual_device từ thư mục gốc vào Container
COPY virtual_device /app/virtual_device

# 5. Mở cổng 8091
EXPOSE 8091

# 6. Lệnh khởi chạy server giả lập khi Container bật
CMD ["python", "-m", "uvicorn", "virtual_device.main:app", "--host", "0.0.0.0", "--port", "8091"]