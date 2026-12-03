# Allegora's index job (sfs_index.py) and search service (search_service.py), one image.
# deploy.sh builds it from a staging folder with these files and helpers/chunking.py, laid out as under platform/.
FROM python:3.12-slim
RUN pip install --no-cache-dir numpy==2.4.2
WORKDIR /app
COPY helpers/chunking.py helpers/chunking.py
COPY gold/allegora/vertex.py gold/allegora/sfs_index.py gold/allegora/search_service.py gold/allegora/retrieval.py gold/allegora/
ENV PYTHONUNBUFFERED=1
CMD ["python", "gold/allegora/search_service.py"]
