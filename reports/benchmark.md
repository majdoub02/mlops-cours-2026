# Benchmark de latence — ibm-hr-attrition, modèle v8

1000 appels par backend, après 10 appels de chauffe · x86_64 · Python 3.12.15

| Backend | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---|---|---|
| sklearn_pipeline | 4.570 | 7.789 | 10.587 |
| onnx_python | 0.079 | 0.135 | 0.193 |
| onnx_batch_100 | 0.263 | 0.425 | 0.558 |

Accélération ONNX vs scikit-learn (P50, 1 ligne) : x57.6
