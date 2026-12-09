import numpy as np

def householder(A):
    """Return the Householder R factor in the input matrix shape."""
    matrix = np.asarray(A)
    r_factor = np.linalg.qr(matrix, mode="r")
    result = np.zeros(matrix.shape, dtype=r_factor.dtype)
    result[:r_factor.shape[0]] = r_factor
    # The supplied reflector also acts on the last length-one column.
    if matrix.shape[0] == matrix.shape[1] and matrix.size:
        result[-1, -1] *= -1
    return result
