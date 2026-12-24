# The computer an employee works on: no network, no keys, only what an office needs.
FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils ripgrep file zip unzip jq \
      libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir openpyxl==3.1.5 xlsxwriter==3.2.9 python-docx==1.2.0 python-pptx==1.0.2 pypdf==6.1.1 pdfplumber==0.11.7 \
      pandas==2.3.3 matplotlib==3.10.6 pillow==11.3.0 weasyprint==66.0
ENV LANG=C.UTF-8 MPLCONFIGDIR=/tmp/mpl XDG_CACHE_HOME=/tmp/cache PYTHONDONTWRITEBYTECODE=1
WORKDIR /workspace
