import numpy as np
from scipy import integrate


def f_x(x, En):
    return np.asarray(x) ** 2 - En


def Numerov(f_in, u_b, up_b, step):
    f = np.asarray(f_in)
    result = np.zeros_like(f, dtype=float)
    result[0] = u_b
    if len(result) == 1:
        return result
    h2 = step ** 2
    result[1] = u_b + up_b * step
    weights = h2 * f / 12
    for index in range(1, len(result) - 1):
        result[index + 1] = (2 * (1 + 5 * weights[index]) * result[index]
                             - (1 - weights[index - 1]) * result[index - 1]) / (1 - weights[index + 1])
    return result


def Solve_Schrod(x, En, u_b, up_b, step):
    values = Numerov(f_x(x, En), u_b, up_b, step)
    return values / np.sqrt(integrate.simpson(values ** 2, x=x))


def count_sign_changes(solv_schrod):
    values = np.asarray(solv_schrod)
    return int(np.count_nonzero(values[:-1] * values[1:] < 0))


def BoundStates(x, Emax, Estep):
    grid = np.asarray(x, dtype=float)
    if len(grid) < 3 or Estep <= 0:
        raise ValueError("A spatial grid and positive energy increment are required")
    step = grid[1] - grid[0]
    states = []
    energy_grid = np.arange(0.0, Emax, Estep)
    for parity in (0, 1):
        quantum = parity
        previous_sign = None
        for start in range(0, len(energy_grid), 2048):
            energies = energy_grid[start:start + 2048]
            # Propagate each independent trial energy in parallel.
            weights = step ** 2 / 12 * (grid[:, None] ** 2 - energies)
            earlier = np.full_like(energies, 1 - parity)
            current = earlier + step * parity
            for i in range(1, len(grid) - 1):
                following = (2 * (1 + 5 * weights[i]) * current
                             - (1 - weights[i - 1]) * earlier) / (1 - weights[i + 1])
                earlier, current = current, following
            signs = np.signbit(current)
            beginning = signs[0] if previous_sign is None else previous_sign
            crossings = np.flatnonzero(np.diff(signs, prepend=beginning))
            for high in energies[crossings]:
                states.append((quantum, float(high)))
                quantum += 2
            previous_sign = signs[-1]
    return sorted(states)
