FROM python:3.12-slim
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1 HF_HOME=/app/data/huggingface

COPY backend/requirements.txt .
# The CPU build of torch avoids several gigabytes of CUDA libraries.
RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY evaluation/questions.json /app/evaluation/questions.json
RUN useradd --create-home appuser && mkdir -p /app/data /app/evaluation/results \
 && chown -R appuser /app/data /app/evaluation
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
