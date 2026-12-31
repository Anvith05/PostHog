FROM python:3.11-slim

# System ffmpeg + a good default font (the pip bundle also works, but system ffmpeg is fastest)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pyproject.toml README.md ./
COPY config ./config
COPY src ./src
RUN pip install --no-cache-dir -e .

# Render output + secrets are mounted at runtime, never baked into the image:
#   docker run -v $PWD/output:/app/output -v $PWD/secrets:/app/secrets yt-autopilot ...
ENV PYTHONPATH=/app/src OUTPUT_DIR=/app/output
CMD ["yt-autopilot", "--help"]
