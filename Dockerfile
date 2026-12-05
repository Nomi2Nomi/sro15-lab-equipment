# СРО №15, вариант 23. Образ приложения учёта лабораторного оборудования.
FROM python:3.12-slim

# Не создаём .pyc и не буферизуем вывод — логи видны в docker logs сразу
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

# Зависимости отдельным слоем: при изменении кода слой берётся из кэша
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Приложение работает от обычного пользователя, а не от root.
# Это требование базовой безопасности: при компрометации процесса
# злоумышленник не получает прав администратора внутри контейнера.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /code
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
