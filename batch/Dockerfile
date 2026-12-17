# Fichier : batch/Dockerfile — image du Job de scoring batch (extension ext/batch-scoring)
# Repart de l'image du pipeline (Labs 2-3) : mêmes versions de scikit-learn, MLflow, pandas
# et Great Expectations que l'entraînement, et le même contrat (dataset.yaml, gx/).
ARG PIPELINE_IMAGE=localhost:5001/scoring-pipeline:1.2.0
FROM ${PIPELINE_IMAGE}

COPY batch/__init__.py batch/score_batch.py batch/
USER 65532:65532
ENTRYPOINT ["python", "-m", "batch.score_batch"]

ARG VERSION=dev
LABEL org.opencontainers.image.title="scoring-batch" \
      org.opencontainers.image.version="${VERSION}"
