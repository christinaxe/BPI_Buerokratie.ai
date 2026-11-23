FROM python:3.10-slim

WORKDIR /app

# Copy only what the package needs to install and run — keeps the image
# small and avoids rebuilding the pip layer for unrelated changes (tests,
# docs, the frontend prototype).
COPY pyproject.toml ./
COPY src ./src
COPY rules ./rules
COPY web ./web
COPY demo ./demo

RUN pip install --no-cache-dir -e ".[web]"

EXPOSE 5001

# Run via Flask's own CLI (not `python -m buerokratie.server`) so we can
# bind 0.0.0.0 without touching server.py's app.run() call, which is tuned
# for local, non-containerized use (127.0.0.1, debug=True).
CMD ["flask", "--app", "buerokratie.server", "run", "--host=0.0.0.0", "--port=5001"]
