import numpy as np


def center(X, divide_sd=True):
    X = np.asarray(X)
    centered = X - X.mean(axis=1, keepdims=True)
    if divide_sd:
        deviation = X.std(axis=1, keepdims=True)
        centered = np.divide(centered, deviation, out=centered, where=deviation > 0)
    return centered


def whiten(X):
    centered = center(X)
    values, vectors = np.linalg.eigh(np.atleast_2d(np.cov(centered)))
    limit = len(values) * max(abs(values)) * np.finfo(float).eps
    scales = np.zeros_like(values)
    scales[values > limit] = 1 / np.sqrt(values[values > limit])
    return (scales[:, None] * vectors.T) @ centered


def ica(X, cycles, tol):
    whitened = whiten(X)
    components = np.zeros((len(whitened), len(whitened)))
    for index, basis in enumerate(components):
        direction = np.random.random(len(basis))
        direction /= np.linalg.norm(direction)
        for _ in range(cycles):
            projection = np.tanh(direction @ whitened)
            updated = (whitened * projection).mean(axis=1) - direction * (1 - projection ** 2).mean()
            earlier = components[:index]
            updated -= (earlier @ updated) @ earlier
            length = np.linalg.norm(updated)
            if length <= np.finfo(float).eps:
                break
            updated /= length
            error = abs(abs(np.dot(direction, updated)) - 1)
            direction = updated
            if error < tol:
                break
        basis[:] = direction
    return components @ whitened
