# Are the item links stronger than chance?

14,963 baskets, 165 items, 6,245 pairs bought together at least once.

## Test for every pair (hypergeometric, Bonferroni-corrected)

Pairs tested: 6,245. Pairs significant at 0.05 after correction: **0**.

| Pair | Baskets together | Lift | p-value | Corrected p |
|---|---|---|---|---|
| seasonal products + soups | 5 | 14.70 | 2.2e-05 | 0.14 |
| cookware + spices | 2 | 44.01 | 0.00092 | 1 |
| flower (seeds) + honey | 2 | 33.36 | 0.0016 | 1 |
| cookware + oil | 3 | 11.84 | 0.0019 | 1 |
| ham + pickled vegetables | 8 | 3.49 | 0.0022 | 1 |

The five pairs with the smallest corrected p-values are shown, whether or not they pass.

## Shuffle test (strongest lift, real data against 200 shuffled shops)

| Minimum shared baskets | Real data | Shuffled shops: median | Shuffled shops: highest | Shuffles at or above the real value |
|---|---|---|---|---|
| 5 | 14.70 | 5.12 | 12.58 | 0 of 200 |
| 10 | 2.39 | 2.35 | 4.20 | 92 of 200 |
| 15 | 1.65 | 1.77 | 2.81 | 155 of 200 |
| 20 | 1.65 | 1.50 | 2.24 | 41 of 200 |

If the real strongest lift is no higher than what shuffled shops (where nothing is linked) produce,
then the top lift values are what chance gives, and lift alone should not be read as a real link.
