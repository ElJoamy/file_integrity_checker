# syntax=docker/dockerfile:1

FROM python:3.12-slim-trixie AS dependencies
WORKDIR /build
RUN python -m venv /opt/venv
COPY pyproject.toml .
# pyproject.toml stays the only list of dependencies. The project itself is not
# installed: its paths (data, secrets, logs) are relative to the source folder.
RUN python -c "import tomllib; print(*tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies'], sep='\n')" > requirements.txt \
    && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: -r requirements.txt

FROM python:3.12-slim-trixie
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app \
    # New named volumes copy this ownership and these permissions.
    && install -d -m 700 -o app -g app data secrets logs
COPY --from=dependencies /opt/venv /opt/venv
# The code belongs to root, so the application cannot modify itself.
COPY alembic.ini launcher.py ./
COPY alembic ./alembic
COPY src ./src
USER app
ENTRYPOINT ["python", "/app/launcher.py"]
CMD ["--help"]
