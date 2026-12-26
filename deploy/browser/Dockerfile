# The browser an employee uses (portal/browser.py): Chromium and nothing else. It runs without a network: every address goes through a door in the portal.
FROM python:3.13-slim
ENV PLAYWRIGHT_BROWSERS_PATH=/browsers LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir playwright==1.66.1 \
 && playwright install --with-deps --only-shell chromium \
 && apt-get install -y --no-install-recommends fonts-noto-core \
 && rm -rf /var/lib/apt/lists/* && chmod -R a+rX /browsers
