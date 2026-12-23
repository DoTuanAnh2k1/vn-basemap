# Tools for the add-ons: osmium, GDAL and the Python packages used by build/*.py. Pillow and numpy are for imagery.
# Keep the Python versions in line with docker/Dockerfile.py.
FROM python:3.12-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gdal-bin libexpat1 osmium-tool postgresql-client \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir osmium==4.0.2 shapely==2.0.6 pyshp==2.3.1 pmtiles==3.4.1 numpy==2.0.2 pillow==11.3.0
WORKDIR /w
