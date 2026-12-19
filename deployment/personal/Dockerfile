FROM python:3.13.5-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.lock.txt .
# Use only the journal's dependencies from the repository's hash-locked set.
RUN python - <<'PY'
import re, pathlib
wanted = set("""alembic annotated-doc annotated-types anyio bcrypt certifi cffi click cryptography dnspython
ecdsa email-validator et-xmlfile fastapi greenlet h11 httpcore httpx idna lxml mako markupsafe
openpyxl psycopg2-binary pyasn1 pycparser pydantic pydantic-core pydantic-settings python-dotenv
python-jose python-multipart rsa six sniffio sqlalchemy starlette typing-extensions typing-inspection uvicorn""".split())
text = pathlib.Path('requirements.lock.txt').read_text()
entries = re.split(r'(?m)(?=^[A-Za-z0-9_.-]+==)', text)
pathlib.Path('journal.lock').write_text(''.join(e for e in entries if e.split('==')[0] in wanted))
PY
RUN pip install --disable-pip-version-check --no-cache-dir --require-hashes --only-binary=:all: -r journal.lock
COPY backend/ ./
COPY deployment/personal/serve.py deployment/personal/personal_admin.py ./
USER 10001
RUN DATABASE_URL=sqlite:///:memory: python -c 'import main, job_worker_cli, outbox_relay_cli'
CMD ["python", "serve.py"]
