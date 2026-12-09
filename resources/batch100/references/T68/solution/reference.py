import numpy as np


def WJ(A, b, eps, x_true, x0, omega):
    matrix, rhs = np.asarray(A), np.asarray(b)
    diagonal = np.diag(matrix)
    iterate = np.array(x0, dtype=np.result_type(matrix, rhs, float), copy=True)
    if eps <= 0 or np.any(diagonal == 0):
        raise ValueError("Jacobi iteration requires a nonzero diagonal and positive tolerance")
    off_diagonal = matrix - np.diag(diagonal)
    scale = omega / diagonal
    for _ in range(1_000_000):
        # Follow the component recurrence printed in the frozen specification.
        updated = scale * (rhs - off_diagonal @ iterate)
        if np.linalg.norm(updated - iterate) < eps:
            return np.linalg.norm(matrix @ updated - rhs), np.linalg.norm(updated - x_true)
        if not np.isfinite(updated).all():
            break
        iterate = updated
    raise RuntimeError("Weighted Jacobi iteration did not converge")
