FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apk add --no-cache \
    curl \
    sqlite \
    bash \
    procps \
    nodejs \
    npm

WORKDIR /app

RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Install claude-code while the build still has network; set prefer-offline so
# Harbor's setup-time reinstall succeeds without network in the task container.
RUN npm install -g @anthropic-ai/claude-code && \
    npm config set prefer-offline true

# Seed the database during image build so the agent starts with data ready.
COPY seed_db.py /app/environment/seed_db.py
RUN mkdir -p /app/data /logs/verifier && python3 /app/environment/seed_db.py

# Task files placed where the agent will find them.
COPY app.py          /app/app.py
COPY insert_batch.py /app/insert_batch.py
COPY logs/           /app/logs/

LABEL maintainer="Pranav Bhardwaj <bhardwajpranav1990@gmail.com>" \
      task_id="sqlite-perf-triple-trap" \
      version="1.0.0"

CMD ["/bin/bash"]
