# Railway builds this file because it is named Dockerfile at the repo root.
# Railway services created since its Config as Code deprecation do not read
# railway.toml, so there is none; the build context is the repo root.
FROM python:3.15-slim

WORKDIR /app

# retrieval brain + web layer
COPY serve/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY kernel.py ./kernel.py
COPY serve/serve.py ./serve.py
# pku_paper() reads one paper's full text live with the corpus fetchers.
COPY build/fetch_corpus.py build/fetch_fulltext.py ./build/

# The ~40MB retrieval index (chunks.sqlite + embeddings.npy) is NOT
# in git. It is rebuilt from public sources by .github/workflows/build-index.yml
# and published as the `index-latest` GitHub Release asset; pull it in at build
# time. Run that workflow ONCE (Actions -> "Build PKU index" -> Run workflow)
# before the first deploy, or this step 404s. The repo is public, so the
# download needs no token. Override INDEX_URL to pin a build.
ARG INDEX_URL=https://github.com/Cureledger/guthrie-agent/releases/download/index-latest/pku_index.tar.gz
# ADD checks the address on every build, so a new index-latest reaches the
# image even when Railway's build cache holds every other layer. (A RUN that
# downloads it would be cached by its unchanged text, keeping the old index.)
ADD $INDEX_URL /tmp/idx.tgz
RUN tar xzf /tmp/idx.tgz -C /app \
    && rm /tmp/idx.tgz \
    && test -f /app/pku_index/chunks.sqlite \
    && test -f /app/pku_index/embeddings.npy \
    && test -f /app/pku_index/meta.json

# bake the MiniLM weights into the image so first request is fast + offline
ENV HF_HUB_DISABLE_XET=1 HF_XET_DISABLE=1 TOKENIZERS_PARALLELISM=false \
    GUTHRIE_INDEX_DIR=/app/pku_index
# The maths libraries start a thread for every core they see, dozens here, and a
# one-sentence embedding then spends its time on the threads: over a second.
ENV OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
RUN python -c "from sentence_transformers import SentenceTransformer; \
    SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', device='cpu')"

EXPOSE 8000
# ANTHROPIC_API_KEY is supplied at runtime (Railway secret), never baked in.
# Shell form so $PORT expands: Railway assigns $PORT and runs this command
# WITHOUT a shell, so `--port ${PORT:-8000}` must be evaluated by `sh -c`
# (a bare exec array would pass the literal string to uvicorn). Falls back to
# 8000 for local `docker run`.
CMD ["sh", "-c", "uvicorn serve:app --host 0.0.0.0 --port ${PORT:-8000}"]
