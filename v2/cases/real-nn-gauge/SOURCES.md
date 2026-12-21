Real-Data Case 1: Linear Residual-Subspace SO(2) Gauge Symmetry

Primary source file:
- source/iris.data
  Source: UCI Machine Learning Repository, Iris dataset (R. A. Fisher, 1936)
  URL: https://archive.ics.uci.edu/ml/machine-learning-databases/iris/iris.data
  Rows: 150 real botanical measurements (4 continuous features + species label)
  SHA-256: 6f608b71a7317216319b4d27b4d9bc84e6abd734eda7872b71a458569e2656c0

What run_case.py verifies against unmodified v2/reality_v2.py:
- Trains a deterministic 2-layer *linear* map in pure Python stdlib on all 150 standardized Iris flowers (150/150 accuracy separating Iris-setosa from non-setosa). The hidden layer is `h = W1 x + b1` with no ReLU or other nonlinearity; this is a linear factorization of the 4-D botanical features into a 2-D residual subspace.
- Applies an exact orthogonal weight symmetry Q(theta) in SO(2) (theta = 1.4 rad) to the hidden weights, biases, and readout vector so every predicted logit y_hat'(x) = y_hat(x) agrees to < 1e-13 across all 150 flowers.
- Verifies via v2/reality_v2.py (verify-proof, adopt-shift, check-probe, undermine-transform, check, impact) that:
  1. Single-neuron interpretability claim (h0 series) breaks under Q(theta) -> FRAME-ARTIFACT (exit 14) on verify-proof/check-probe; undermine-transform demotes only that claim to VALID-LOCAL-ONLY (exit 19), leaving the basis-dependent foundation intact (impact undermined=no) and the adopted measure HOLDS (exit 0).
  2. Readout logit (w0*h0 + w1*h1) and hidden-layer L2 norm (sqrt(h0^2 + h1^2)) survive Q(theta) -> REFUSED probe-is-invariant (exit 3) on verify-proof and INVARIANT-UNDER (exit 16) on check-probe, including after the h0 claim has been demoted.
