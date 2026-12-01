"""Sample size for the recommended mixed design, using the same formula as G*Power's
'ANOVA: Repeated measures, within factors' (noncentral F, lambda = f^2 * N * m / (1 - rho)).

Usage: python tools/sample_size.py [--f 0.25] [--m 6] [--groups 2] [--rho 0.5] [--alpha 0.05] [--power 0.8]
"""
import argparse
from scipy import stats


def power(N, f, m, k, rho, alpha):
    lam = f * f * N * m / (1 - rho)
    df1, df2 = m - 1, (N - k) * (m - 1)
    crit = stats.f.ppf(1 - alpha, df1, df2)
    return 1 - stats.ncf.cdf(crit, df1, df2, lam)


def main():
    ap = argparse.ArgumentParser()
    for k, v in dict(f=0.25, m=6, groups=2, rho=0.5, alpha=0.05, power=0.8).items():
        ap.add_argument(f"--{k}", type=type(v), default=v)
    a = ap.parse_args()
    N = a.groups + 1
    while power(N, a.f, a.m, a.groups, a.rho, a.alpha) < a.power: N += 1
    print(f"Minimum N = {N} (achieved power {power(N, a.f, a.m, a.groups, a.rho, a.alpha):.3f}) "
          f"for f = {a.f}, {a.m} within-subject conditions, {a.groups} groups, rho = {a.rho}, alpha = {a.alpha}")


if __name__ == "__main__":
    main()
