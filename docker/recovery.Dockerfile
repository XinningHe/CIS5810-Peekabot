# CPU-only map/API service. YOLO/webcam inference stays in the host client.
FROM python:3.12-slim-bookworm AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements/recovery.lock ./requirements/recovery.lock
RUN pip install --no-cache-dir -r requirements/recovery.lock
COPY pyproject.toml README.md ./
COPY peekabot ./peekabot
COPY configs ./configs
RUN pip install --no-cache-dir --no-deps .

# Runtime depends on this marker, so module tests gate the image build.
FROM app AS validated
COPY tests ./tests
RUN python -m pytest && touch /app/tests-passed

FROM app AS runtime
COPY --from=validated /app/tests-passed ./tests-passed
COPY scripts/smoke_recovery_map.py ./scripts/smoke_recovery_map.py
RUN useradd --create-home --uid 10001 peekabot
USER peekabot
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=2)" || exit 1
CMD ["python", "-m", "uvicorn", "peekabot.web.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

# Optional CPU-only saved-frame depth replay. Weights/source/recordings are
# read-only mounts, never baked into the image. This does not expose a webcam
# or provide Apple MPS in Linux. Existing runtime target remains unchanged.
FROM app AS depth-replay
USER root
RUN apt-get update && apt-get install -y --no-install-recommends git libglib2.0-0 libgl1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.2.2 torchvision==0.17.2 --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir 'numpy<2' 'opencv-python-headless>=4.8,<4.12'
ENTRYPOINT ["python", "-m", "peekabot.depth"]
