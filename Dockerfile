FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY nucleo ./nucleo
COPY tutores_service ./tutores_service
COPY sesiones_service ./sesiones_service
COPY bff_estudiante ./bff_estudiante
USER app
CMD ["uvicorn", "tutores_service.main:app", "--host", "0.0.0.0", "--port", "8001"]
