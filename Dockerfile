FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir numpy
COPY . .
ENV PYTHONPATH=/app/src HOST=0.0.0.0 PORT=7860
EXPOSE 7860
CMD ["python", "-m", "fde_agent.server"]
