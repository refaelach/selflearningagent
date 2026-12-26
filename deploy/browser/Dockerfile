# The browser an employee uses (portal/browser.py): Chromium and nothing else. It runs without a network: every address goes through a door in the portal.
FROM python:3.13-slim
ENV PLAYWRIGHT_BROWSERS_PATH=/browsers LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
# libatomic1: what Playwright itself runs on needs it, and the slim image is without.
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libatomic1 fonts-noto-core \
 && pip install --no-cache-dir playwright==1.66.1 \
 && playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/* && chmod -R a+rX /browsers
