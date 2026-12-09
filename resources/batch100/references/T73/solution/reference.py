import numpy as np


def KL_divergence(p, q):
    p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
    active = p > 0
    if np.any(q[active] == 0):
        return float("inf")
    return float(np.dot(p[active], np.log2(p[active] / q[active])))


def mutual_info(channel, prior):
    channel, prior = np.asarray(channel), np.asarray(prior)
    output = channel @ prior
    return sum(weight * KL_divergence(conditional, output)
               for weight, conditional in zip(prior, channel.T) if weight > 0)


def blahut_arimoto(channel, e):
    channel = np.asarray(channel, dtype=float)
    if e <= 0:
        raise ValueError("The convergence threshold must be positive")
    prior = np.random.uniform(size=channel.shape[1])
    prior /= prior.sum()
    rate = mutual_info(channel, prior)
    for _ in range(100_000):
        output = channel @ prior
        divergences = np.array([KL_divergence(row, output) for row in channel.T])
        prior *= np.exp(divergences - divergences.max())
        prior /= prior.sum()
        new_rate = mutual_info(channel, prior)
        if abs(new_rate - rate) < e:
            return new_rate
        rate = new_rate
    raise RuntimeError("Channel capacity iteration did not converge")
