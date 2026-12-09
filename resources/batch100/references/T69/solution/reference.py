import numpy as np


def init_matrix(dim, noise):
    matrix = np.diag(np.arange(1.0, dim + 1))
    matrix += noise * np.random.normal(size=(dim, dim))
    return (matrix + matrix.T) * 0.5


def davidson_solver(matrixA, num_eigenvalues, threshold):
    matrix = np.asarray(matrixA)
    diagonal = np.diag(matrix)
    n = len(diagonal)
    k = num_eigenvalues
    if not 0 < k <= n or threshold <= 0:
        raise ValueError("Invalid eigensolver dimensions or tolerance")
    order = np.argsort(diagonal)
    basis = np.eye(n)[:, order[:k]]
    product = matrix @ basis
    while True:
        values, vectors = np.linalg.eigh(basis.T @ product)
        values, vectors = values[:k], vectors[:, :k]
        ritz = basis @ vectors
        residuals = product @ vectors - ritz * values
        active = np.linalg.norm(residuals, axis=0) > threshold
        if not np.any(active) or basis.shape[1] == n:
            return values
        corrections = []
        for value, residual in zip(values[active], residuals[:, active].T):
            gap = value - diagonal
            correction = np.divide(residual, gap, out=residual.copy(),
                                   where=np.abs(gap) > np.finfo(float).eps)
            for _ in range(2):
                correction -= basis @ (basis.T @ correction)
                for direction in corrections:
                    correction -= np.dot(direction, correction) * direction
            length = np.linalg.norm(correction)
            if length > 1e-13:
                corrections.append(correction / length)
        if not corrections:
            for column in order:
                direction = np.eye(1, n, k=int(column))[0] - basis @ basis[column]
                length = np.linalg.norm(direction)
                if length > 1e-13:
                    corrections.append(direction / length)
                    break
        added = np.column_stack(corrections)[:, :n - basis.shape[1]]
        basis = np.column_stack((basis, added))
        product = np.column_stack((product, matrix @ added))
