# Candidate recovery runtime: exact wheel plus its declared rules extra.
# Build context: one already verified Atraxis wheel, never the source tree.
ARG BASE
FROM ${BASE}
RUN apt-get update \
    && apt-get install --no-install-recommends -y libmagic1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY atraxis-*-py3-none-any.whl /tmp/candidate/
RUN set -eu; set -- /tmp/candidate/atraxis-*-py3-none-any.whl; test "$#" = 1; \
    pip install --no-cache-dir "$1[rules]"; \
    python -c "import atraxis.server; from atropos_client.client import RuleClient"; \
    rm -rf /tmp/candidate; \
    useradd --uid 10001 --no-create-home atraxis
USER 10001:10001
EXPOSE 9810
ENTRYPOINT ["atraxis"]
CMD ["serve", "--config", "/etc/atraxis/atraxis.yml"]
