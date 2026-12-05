# S9: the views image, Cloud Run service meridian-views (deploy.toml [services.views], image [images] views). Phase 2's
# views (Data-Pipeline/meridian/views.py) and the website (Data-Pipeline/site, S11) on one block. From the repo root:
#   docker build -f Model-Deployment/views/Dockerfile -t meridian-views .
#   docker run --rm -p 8080:8080 -e MERIDIAN_RUN_ID=<run_id> -e MERIDIAN_BLOCK_URI=gs://... meridian-views
# The block is not in the image (it holds real names): views/start.py copies it from the private block bucket at
# start. Model-Deployment/views/Dockerfile.dockerignore says which files reach the build.

# The website: static files only, so Node stays in this stage
FROM node:20-slim AS site
WORKDIR /site
COPY Data-Pipeline/site/package.json Data-Pipeline/site/package-lock.json ./
RUN npm ci
COPY Data-Pipeline/site/ ./
# The risk service's URL, for the browser's Check it (lib.js RISK): views.yml passes it. Without it the site calls
# /risk, which only Vite's dev server proxies, so Check it fails on Cloud Run. Declared here, after npm ci, so a
# changed URL rebuilds only the site
ARG VITE_RISK_URL=""
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080
WORKDIR /app
# views.py needs the standard library and the scanner's tree-sitter (imported through pushcheck -> join -> scan),
# at Data-Pipeline/requirements.txt's versions
RUN pip install --no-cache-dir tree-sitter==0.23.2 tree-sitter-python==0.23.6
# What views.py reads: the package, its config and schema, the KB's named queries, the committed LLM cache (read
# only, the LLM is never called) and the fixture acme/shop (tests/test_kb.py builds it, decision 8)
COPY Data-Pipeline/meridian.toml Data-Pipeline/retirements.toml Data-Pipeline/settings.toml Data-Pipeline/schema.sql Data-Pipeline/KNOWLEDGE-BASE.md Data-Pipeline/
COPY Data-Pipeline/llm_cache/ Data-Pipeline/llm_cache/
# The block's texts, saved once per block (views.py --save-texts): read at start instead of written (~95 s)
COPY Data-Pipeline/views_cache/ Data-Pipeline/views_cache/
COPY Data-Pipeline/tests/__init__.py Data-Pipeline/tests/test_kb.py Data-Pipeline/tests/
COPY Data-Pipeline/meridian/ Data-Pipeline/meridian/
COPY --from=site /site/dist/ site/
# The system panel (/api/system): views/system.py reads deploy.toml through deploy_config.py
COPY Model-Deployment/deploy.toml Model-Deployment/deploy_config.py Model-Deployment/
COPY Model-Deployment/views/__init__.py Model-Deployment/views/start.py Model-Deployment/views/system.py Model-Deployment/views/

# Not root: the service only reads its files and writes the block's copy to /tmp
RUN useradd --system --no-create-home --uid 10001 views
USER views
CMD ["python", "/app/Model-Deployment/views/start.py"]
