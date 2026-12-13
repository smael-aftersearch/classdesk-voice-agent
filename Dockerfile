# ClassDesk Voice Agent — stdlib-only Python, no pip installs needed.
FROM python:3.12-slim

WORKDIR /app
COPY classdesk/ classdesk/
COPY simulate.py .

# Hosts (Render/Fly/Railway) inject PORT; HOST must be 0.0.0.0 in a container.
ENV HOST=0.0.0.0 \
    PORT=8080
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python3 -c "import os,urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT','8080')}/health\")"

CMD ["python3", "-m", "classdesk.server"]
