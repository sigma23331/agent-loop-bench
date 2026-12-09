from functools import reduce

import numpy as np


def ket(dim, args):
    indices = np.atleast_1d(args)
    dimensions = np.broadcast_to(dim, indices.shape)
    state = np.zeros(np.prod(dimensions))
    state[np.ravel_multi_index(indices, dimensions)] = 1
    return state[:, None]


def tensor(*args):
    return reduce(np.kron, args) if args else np.array(1.0)


def _one_particle(rails):
    return [1 << slot for slot in range(rails)]


def multi_rail_encoding_state(rails):
    size = 2 ** rails
    vector = np.zeros(size * size)
    for index in _one_particle(rails):
        vector[index * (size + 1)] = 1 / np.sqrt(rails)
    return np.outer(vector, vector)


def apply_channel(K, rho, sys=None, dim=None):
    if sys is None:
        return sum(operator @ rho @ operator.conj().T for operator in map(np.asarray, K))
    dims = tuple(dim)
    length = len(dims)
    data = np.asarray(rho).reshape(dims + dims)
    for subsystem in sys:
        axis = subsystem - 1
        reordered = np.moveaxis(data, (axis, axis + length), (0, 1))
        changed = sum(np.einsum("ai,ij...,bj->ab...", operator, reordered, operator.conj())
                      for operator in map(np.asarray, K))
        data = np.moveaxis(changed, (0, 1), (axis, axis + length))
    return data.reshape(np.shape(rho))


def generalized_amplitude_damping_channel(gamma, N):
    survival = np.sqrt(1 - gamma)
    return [
        np.sqrt(1 - N) * np.diag([1, survival]),
        np.sqrt(gamma * (1 - N)) * np.array([[0, 1], [0, 0]]),
        np.sqrt(N) * np.diag([survival, 1]),
        np.sqrt(gamma * N) * np.array([[0, 0], [1, 0]]),
    ]


def output_state(rails, gamma_1, N_1, gamma_2, N_2):
    state = multi_rail_encoding_state(rails)
    dimensions = [2] * (2 * rails)
    state = apply_channel(generalized_amplitude_damping_channel(gamma_1, N_1),
                          state, range(1, rails + 1), dimensions)
    return apply_channel(generalized_amplitude_damping_channel(gamma_2, N_2),
                         state, range(rails + 1, 2 * rails + 1), dimensions)


def measurement(rails):
    local = np.zeros(2 ** rails)
    local[_one_particle(rails)] = 1
    return np.diag(tensor(local, local))


def syspermute(X, perm, dim):
    dimensions = tuple(dim)
    order = [subsystem - 1 for subsystem in perm]
    axes = order + [subsystem + len(dimensions) for subsystem in order]
    return np.asarray(X).reshape(dimensions * 2).transpose(axes).reshape(np.shape(X))


def partial_trace(X, sys, dim):
    kept = [index for index in range(1, len(dim) + 1) if index not in sys]
    kept_size = int(np.prod([dim[index - 1] for index in kept]))
    traced_size = int(np.prod([dim[index - 1] for index in sys]))
    reordered = syspermute(X, kept + list(sys), dim)
    squares = reordered.reshape(kept_size, traced_size, kept_size, traced_size)
    return np.trace(squares, axis1=1, axis2=3)


def entropy(rho):
    eigenvalues = np.linalg.eigvalsh(rho)
    positive = eigenvalues[eigenvalues > np.finfo(float).eps]
    return -np.dot(positive, np.log2(positive))


def coherent_inf_state(rho_AB, dimA, dimB):
    return entropy(partial_trace(rho_AB, [1], [dimA, dimB])) - entropy(rho_AB)


def rate(rails, gamma_1, N_1, gamma_2, N_2):
    state = output_state(rails, gamma_1, N_1, gamma_2, N_2)
    indices = [a * 2 ** rails + b for a in _one_particle(rails) for b in _one_particle(rails)]
    reduced = state[np.ix_(indices, indices)]
    probability = np.trace(reduced).real
    if probability == 0:
        return 0.0
    info = coherent_inf_state(reduced / probability, rails, rails)
    return probability * info / rails
