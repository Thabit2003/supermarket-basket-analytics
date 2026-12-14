"""
demand_forecaster.py

DemandForecaster: predicts the next few months of baskets (for the whole shop or for one item)
with TIME SERIES methods and LINEAR REGRESSION.

The monthly basket counts form a time series. Five methods are compared:
    last value       "next month = this month" (the naive baseline every method must beat)
    moving average   the mean of the last 3 months (smoothing)
    linear trend     simple linear regression   y = a + b*t
    trend + quarter  multiple regression: the trend plus a dummy (0/1) variable for each quarter
    trend + month    multiple regression: the trend plus a dummy for each calendar month

The regressions are ordinary least squares (OLS), solved with numpy.linalg.lstsq.
For a regression the report gives the usual numbers: the coefficients with their standard errors
and t-statistics, R squared and adjusted R squared, the residual standard deviation and the
Durbin-Watson statistic (are the errors independent, or is there a pattern left?).

How the best method is chosen (a ROLLING ONE-STEP-AHEAD BACKTEST): for each of the last `holdout`
months, fit on everything before it, predict it, and compare with what really happened, using the
mean absolute error (MAE). The RMSE of the winner sets the "likely range" drawn around the forecast
(1.28 standard deviations is about an 80% range, if the future behaves like the past).

Honest limits: there are only 24 months of history, so a month dummy rests on two observations at
most, and a regression with many dummies can fit the past well and still predict badly (overfitting).
A forecast is an estimate, not a plan.
"""

import numpy as np

from src.errors import BasketAtlasError


class ForecastError(BasketAtlasError):
    """Raised when a forecast cannot be made (too little data, bad setting)."""


def _next_month(month):
    year, number = int(month[:4]), int(month[5:7])
    return f"{year + number // 12}-{number % 12 + 1:02d}"


def _months_between(first, last):
    months, month = [], first
    while month <= last:
        months.append(month)
        month = _next_month(month)
    return months


MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
T_LIMIT = 2.0          # |t| above this is called "significant" (roughly the 5% level)


# The methods live in two tables instead of a chain of if/elif. To add a method you add one entry
# here and nothing else changes: the class is open for extension and closed for modification.
#
# SIMPLE_METHODS: a rule that turns the history into ONE number (used for every month ahead).
SIMPLE_METHODS = {
    "last value": lambda values: float(values[-1]),
    "moving average": lambda values: float(values[-3:].mean()),
}
# SEASON_TERMS: the extra 0/1 (dummy) columns each regression adds to the trend, as
# (column name, test on the month number 1-12). The plain trend adds none.
SEASON_TERMS = {
    "linear trend": [],
    "trend + quarter": [(f"Q{q}", lambda m, q=q: (m - 1) // 3 + 1 == q) for q in (2, 3, 4)],
    "trend + month": [(MONTH_NAMES[n - 1], lambda m, n=n: m == n) for n in range(2, 13)],
}


def _design(method, t, month_numbers):
    """The matrix X of a regression: one row per month, one column per term. Returns (X, term names)."""
    t = np.asarray(t, dtype=float)
    columns, names = [np.ones(len(t)), t], ["intercept", "t (per month)"]
    for name, test in SEASON_TERMS[method]:
        columns.append(np.array([1.0 if test(m) else 0.0 for m in month_numbers]))
        names.append(name)
    return np.column_stack(columns), names


def _ols(X, y):
    """Ordinary least squares. Returns the coefficients and every standard quality number."""
    y = np.asarray(y, dtype=float)
    n, p = X.shape
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    fitted = X @ beta
    residuals = y - fitted
    ss_res = float((residuals ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    df = n - p
    r2 = 1 - ss_res / ss_tot if ss_tot > 1e-12 else None
    adjusted = 1 - (1 - r2) * (n - 1) / df if (r2 is not None and df > 0) else None
    se = t_stat = None
    sigma = float(np.sqrt(ss_res / df)) if df > 0 else None
    if df > 0:
        covariance = (ss_res / df) * np.linalg.pinv(X.T @ X)
        se = np.sqrt(np.clip(np.diag(covariance), 0, None))
        with np.errstate(divide="ignore", invalid="ignore"):
            # a perfect fit has no error at all, so a non-zero coefficient is infinitely significant
            t_stat = np.where(se > 1e-9, beta / se, np.where(np.abs(beta) > 1e-9, np.sign(beta) * np.inf, 0.0))
    watson = float((np.diff(residuals) ** 2).sum() / ss_res) if ss_res > 1e-12 else None
    return {"beta": beta, "fitted": fitted, "residuals": residuals, "se": se, "t": t_stat,
            "r2": r2, "adjusted_r2": adjusted, "sigma": sigma, "durbin_watson": watson, "df": df}


def _clean(value, digits=3):
    """A float for JSON: None for anything missing or not finite."""
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), digits)


class DemandForecaster:

    REGRESSIONS = tuple(SEASON_TERMS)
    METHODS = tuple(SIMPLE_METHODS) + REGRESSIONS

    def __init__(self, repository):
        self.repository = repository

    # ------------------------------------------------------------------
    def _calendar(self, baskets):
        dates = [b["purchase_date"][:7] for b in baskets]
        return _months_between(min(dates), max(dates))

    def monthly_series(self, item=None):
        """[(month, baskets)] with a 0 for every month without a sale, so the months are continuous."""
        every = self.repository.search_baskets()
        if not every:
            return []
        item = str(item).strip().lower() if item else None      # same tidying as the repository
        counts = {}
        for basket in every:
            if item is None or item in basket["items"]:
                month = basket["purchase_date"][:7]
                counts[month] = counts.get(month, 0) + 1
        if not counts:
            return []
        # the whole shop's calendar is used even for one item, so months with no sale show as 0
        return [(m, counts.get(m, 0)) for m in self._calendar(every)]

    # ------------------------------------------------------------------
    @staticmethod
    def _predict(method, months, values, ahead):
        """Predict `ahead` months after the given history. months are 'YYYY-MM' labels."""
        values = np.asarray(values, dtype=float)
        if method in SIMPLE_METHODS:
            return [SIMPLE_METHODS[method](values)] * ahead
        # a regression: fit on the history, then evaluate the same formula for the coming months
        n = len(values)
        history_months = [int(m[5:7]) for m in months]
        X, _ = _design(method, np.arange(n), history_months)
        beta = _ols(X, values)["beta"]
        future_months, label = [], months[-1]
        for _ in range(ahead):
            label = _next_month(label)
            future_months.append(int(label[5:7]))
        Xf, _ = _design(method, np.arange(n, n + ahead), future_months)
        return [max(0.0, float(v)) for v in Xf @ beta]

    # ------------------------------------------------------------------
    @staticmethod
    def _regression_report(method, months, values):
        """The full regression table for one method fitted on the whole history."""
        X, names = _design(method, np.arange(len(values)), [int(m[5:7]) for m in months])
        fit = _ols(X, values)
        terms = []
        for i, name in enumerate(names):
            terms.append({"term": name, "coefficient": _clean(fit["beta"][i]),
                          "std_error": _clean(fit["se"][i]) if fit["se"] is not None else None,
                          "t": _clean(fit["t"][i]) if fit["t"] is not None else None})
        slope_t = terms[1]["t"]
        raw_t = float(fit["t"][1]) if fit["t"] is not None else None
        return {
            "method": method, "terms": terms, "observations": len(values), "parameters": len(names),
            "r2": _clean(fit["r2"]), "adjusted_r2": _clean(fit["adjusted_r2"]),
            "residual_std": _clean(fit["sigma"], 2), "durbin_watson": _clean(fit["durbin_watson"], 2),
            "slope": terms[1]["coefficient"], "slope_t": slope_t,
            "slope_significant": raw_t is not None and abs(raw_t) > T_LIMIT,
            "residuals": [round(float(r), 2) for r in fit["residuals"]],
        }

    @staticmethod
    def _decomposition(months, values):
        """Classic additive decomposition: value = trend line + seasonal effect + noise."""
        values = np.asarray(values, dtype=float)
        X, _ = _design("linear trend", np.arange(len(values)), [])
        fit = _ols(X, values)
        detrended = fit["residuals"]
        effect = {}
        for label, value in zip(months, detrended):
            effect.setdefault(int(label[5:7]), []).append(value)
        seasonal = {m: float(np.mean(v)) for m, v in effect.items()}
        noise = [float(r - seasonal[int(label[5:7])]) for label, r in zip(months, detrended)]
        return {
            "trend": [round(float(v), 2) for v in fit["fitted"]],
            "seasonal": [{"month": MONTH_NAMES[m - 1], "effect": round(seasonal.get(m, 0.0), 2)} for m in range(1, 13)],
            "noise_std": round(float(np.std(noise)), 2),
            "noise_share": _clean(float(np.var(noise) / np.var(values)) if np.var(values) > 1e-12 else None, 3),
        }

    def forecast(self, item=None, months=3, holdout=6):
        """Backtest the five methods, then forecast `months` ahead with the best one."""
        if not 1 <= months <= 12:
            raise ForecastError("months must be between 1 and 12.")
        if not 2 <= holdout <= 12:
            raise ForecastError("holdout must be between 2 and 12.")
        series = self.monthly_series(item)
        if not series:
            raise ForecastError("There are no sales to forecast.")
        if len(series) < holdout + 12:
            raise ForecastError(f"At least {holdout + 12} months of history are needed.")
        labels = [m for m, _ in series]
        values = [v for _, v in series]
        n = len(values)

        # the rolling backtest: for each hidden month, fit on the months before it and predict it
        actual = values[-holdout:]
        scores, predictions = {}, {}
        for method in self.METHODS:
            predicted = [self._predict(method, labels[:i], values[:i], 1)[0] for i in range(n - holdout, n)]
            predictions[method] = predicted
            errors = np.abs(np.asarray(actual) - np.asarray(predicted))
            scores[method] = {"mae": round(float(errors.mean()), 2),
                              "rmse": round(float(np.sqrt((errors ** 2).mean())), 2)}
        chosen = min(self.METHODS, key=lambda m: (scores[m]["mae"], self.METHODS.index(m)))
        spread = 1.28 * scores[chosen]["rmse"]               # 1.28 standard deviations ~ an 80% range

        future = self._predict(chosen, labels, values, months)
        label, rows = labels[-1], []
        for value in future:
            label = _next_month(label)
            rows.append({"month": label, "forecast": round(value, 1),
                         "low": round(max(0.0, value - spread), 1), "high": round(value + spread, 1)})

        best_regression = min(self.REGRESSIONS, key=lambda m: (scores[m]["mae"], self.REGRESSIONS.index(m)))
        return {
            "item": item, "method": chosen, "scores": scores, "spread": round(spread, 1),
            "history": [{"month": m, "baskets": v} for m, v in series],
            "backtest": [{"month": m, "actual": a, "predicted": round(p, 1)}
                         for m, a, p in zip(labels[-holdout:], actual, predictions[chosen])],
            "forecast": rows,
            "beats_baseline": scores[chosen]["mae"] < scores["last value"]["mae"],
            "trend": self._regression_report("linear trend", labels, values),
            "model": self._regression_report(best_regression, labels, values),
            "decomposition": self._decomposition(labels, values),
        }

    # ------------------------------------------------------------------
    def forecast_items(self, top=20, min_baskets=24):
        """Next month for every item that sells often enough: a stocking table.

        For each item a straight line is fitted to its monthly basket counts (simple linear
        regression). If the slope is significant (|t| > 2) the line is used for the forecast and the
        item is called rising or falling. Otherwise the item is called steady and its forecast is
        the average of its last 3 months, because a flat line through noise is the honest answer.

        Because many items are tested at once, some will look significant by chance: about 5% of
        them even if nothing is going on. 'expected_by_chance' says how many that is.
        """
        if not 1 <= top <= 200:
            raise ForecastError("top must be between 1 and 200.")
        every = self.repository.search_baskets()
        if not every:
            raise ForecastError("There are no sales to forecast.")
        calendar = self._calendar(every)
        if len(calendar) < 12:
            raise ForecastError("At least 12 months of history are needed.")
        position = {m: i for i, m in enumerate(calendar)}
        counts = {}
        for basket in every:
            index = position[basket["purchase_date"][:7]]
            for name in basket["items"]:
                counts.setdefault(name, np.zeros(len(calendar)))[index] += 1

        t = np.arange(len(calendar))
        X, _ = _design("linear trend", t, [])
        next_t = len(calendar)
        rows = []
        for name, series in counts.items():
            if series.sum() < min_baskets:
                continue
            fit = _ols(X, series)
            slope, slope_t = float(fit["beta"][1]), None
            if fit["t"] is not None:
                slope_t = float(fit["t"][1])
            significant = slope_t is not None and abs(slope_t) > T_LIMIT
            if significant:
                forecast = max(0.0, float(fit["beta"][0] + slope * next_t))
                label = "rising" if slope > 0 else "falling"
            else:
                forecast, label = float(series[-3:].mean()), "steady"
            rows.append({"item": name, "baskets": int(series.sum()), "forecast": round(forecast, 1),
                         "last_month": int(series[-1]), "slope": round(slope, 3),
                         "t": _clean(slope_t, 2), "status": label})
        if not rows:
            raise ForecastError("No item sells often enough to forecast.")
        rows.sort(key=lambda r: (-r["forecast"], r["item"]))
        return {
            "month": _next_month(calendar[-1]), "tested": len(rows),
            "rising": sum(r["status"] == "rising" for r in rows),
            "falling": sum(r["status"] == "falling" for r in rows),
            "expected_by_chance": round(0.05 * len(rows), 1),
            "items": rows[:top],
            "movers": [r for r in sorted(rows, key=lambda r: (-abs(r["t"]) if r["t"] is not None else float("-inf"), r["item"]))
                       if r["status"] != "steady"][:top],
        }
