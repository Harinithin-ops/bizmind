import math

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import mean_absolute_error, root_mean_squared_error, roc_auc_score

from .ingestion import MONEY, DataIssue
from .currency import DEFAULT_CURRENCY, SYMBOL_CURRENCIES, format_amount


MISSING = "Not available – Required data columns are missing."
METRICS = {
    "revenue": "Total revenue", "sales": "Total sales", "expense": "Expenses", "profit": "Net profit", "gross_profit": "Gross profit",
    "margin": "Profit margin", "expense_ratio": "Expense ratio", "growth": "Revenue growth",
    "orders": "Orders", "average_order": "Average order value", "customers": "Customers",
    "new_customers": "New observed customers", "returning_customers": "Returning customers",
    "retention": "Month-over-month retention", "customer_growth": "Customer growth",
    "employees": "Employees", "salary": "Average reported salary", "attendance": "Average attendance",
    "stock": "Reported stock", "low_stock": "Low-stock items", "units": "Units sold or demanded",
    "spend": "Marketing spend", "conversion_rate": "Conversion rate", "cac": "Customer acquisition cost",
    "roas": "Return on marketing spend", "movement": "Net inventory movement",
}
CURRENCY_METRICS = MONEY | {"gross_profit", "average_order", "cac", "sales"}
LIMITATIONS = [
    "Explicit currencies are shown as reported.",
    "Customer history starts at the first observation in the uploaded file.",
    "Missing and invalid cells are excluded from calculations. Duplicate rows are kept unless removed in the version settings.",
]


def finite(value):
    return round(float(value), 6) if pd.notna(value) and math.isfinite(value) else None


def numeric_profiles(frame, mappings, currency_hints=None):
    mapped = set(mappings.values())
    currency_columns = currency_hints or {}
    profiles = []
    for name, values in frame.select_dtypes(include="number").items():
        if name in mapped or name in currency_columns:
            continue
        profile = {"name": name, "count": int(values.count()), "missing": int(values.isna().sum()),
                   "minimum": finite(values.min()), "average": finite(values.mean()), "maximum": finite(values.max())}
        profiles.append(profile)
    return profiles


def forecast(series):
    series = series.dropna()
    if len(series) < 9 or not np.all(np.diff(series.index.asi8) == 1):
        return {"status": "insufficient", "reason": "A forecast needs at least nine consecutive observed months."}
    values = series.to_numpy(dtype=float)
    validation_start = max(6, len(values) - max(3, len(values) // 4))
    methods = {
        "Last observed month": lambda history, steps: np.repeat(history[-1], steps),
        "Linear trend": lambda history, steps: LinearRegression().fit(
            np.arange(len(history)).reshape(-1, 1), history
        ).predict(np.arange(len(history), len(history) + steps).reshape(-1, 1)),
    }
    if validation_start >= 12:
        methods["Seasonal baseline"] = lambda history, steps: np.resize(history[-12:], steps)
    actual = values[validation_start:]
    candidates = []
    for label, method in methods.items():
        predicted = method(values[:validation_start], len(actual))
        candidates.append((mean_absolute_error(actual, predicted), label, predicted))
    mae, selected, predicted = min(candidates, key=lambda item: item[0])
    rmse = root_mean_squared_error(actual, predicted)
    future = methods[selected](values, 3)
    dates = pd.period_range(series.index[-1] + 1, periods=3, freq="M")
    nonzero = actual != 0
    mape = finite(100 * np.mean(np.abs((actual[nonzero] - predicted[nonzero]) / actual[nonzero]))) if nonzero.any() else None
    radius = 1.96 * rmse
    return {
        "status": "ready", "model": selected, "mae": finite(mae), "rmse": finite(rmse), "mape": mape,
        "validation_months": len(actual),
        "points": [{"period": str(period), "value": finite(value), "lower": finite(value - radius), "upper": finite(value + radius)}
                   for period, value in zip(dates, future)],
        "reason": "Three months projected from completed observations. The bands approximate uncertainty using held-out forecast errors.",
    }


def churn_model(frame, mappings):
    required = {"date", "churn", "customer"}
    features = [role for role in ("revenue", "quantity") if role in mappings]
    if not required <= mappings.keys() or not features:
        return {"status": "insufficient", "reason": "Customer ID, dated observations, a churn outcome and a numeric activity measure are required."}
    source = frame[[mappings[role] for role in ("customer", "date", "churn", *features)]].copy()
    source.columns = ["customer", "date", "churn", *features]
    source = source.dropna(subset=["customer", "date"]).sort_values("date")
    grouped = source.groupby("customer", sort=False, observed=True)
    prior = grouped[features].cumsum() - source[features]
    source[features] = prior
    source["prior_observations"] = grouped.cumcount()
    predictors = [*features, "prior_observations"]
    labeled = source.dropna(subset=["churn", *predictors]).groupby("customer", sort=False).tail(1).sort_values("date")
    if len(labeled) < 60:
        return {"status": "insufficient", "reason": "At least 60 customers with labeled outcomes and earlier activity are required."}
    cutoff = labeled["date"].iloc[int(len(labeled) * 0.75)]
    train = labeled[labeled.date.lt(cutoff)]
    test = labeled[labeled.date.ge(cutoff)]
    if min(len(train), len(test)) < 10 or train.churn.nunique() != 2 or test.churn.nunique() != 2:
        return {"status": "insufficient", "reason": "Both churn outcomes must appear in separate training and evaluation periods."}
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced"))
    model.fit(train[predictors], train.churn.astype(int))
    auc = roc_auc_score(test.churn.astype(int), model.predict_proba(test[predictors])[:, 1])
    pending = source.groupby("customer", sort=False).tail(1).dropna(subset=predictors)
    pending = pending[pending.churn.isna() & pending.date.ge(cutoff)]
    estimates = model.predict_proba(pending[predictors])[:, 1] if len(pending) else []
    return {"status": "ready", "model": "Logistic regression", "auc": finite(auc),
            "validation_customers": len(test), "scored_customers": len(pending),
            "high_risk": int(np.sum(np.asarray(estimates) >= 0.7)),
            "reason": "Risk scores use prior recorded activity and are intended for prioritizing review. Scores are not calibrated probabilities."}


def analyze(frame, mappings, filters=None, currency_hints=None):
    filters = filters or {}
    if filters.get("start") or filters.get("end"):
        if "date" not in mappings:
            raise DataIssue("This dataset has no mapped date column.")
        dates = frame[mappings["date"]]
        if filters.get("start"):
            frame = frame[dates.ge(pd.Timestamp(filters["start"]))]
        if filters.get("end"):
            frame = frame[dates.loc[frame.index].lt(pd.Timestamp(filters["end"]) + pd.Timedelta(days=1))]
    for role in ("category", "segment"):
        if value := filters.get(role):
            if role not in mappings:
                raise DataIssue(f"This dataset has no mapped {role} column.")
            frame = frame[frame[mappings[role]].astype("string").eq(value)]
    s = lambda role: frame[mappings[role]] if role in mappings else None
    date = s("date")
    period = date.dt.to_period("M") if date is not None else None
    money = MONEY.intersection(mappings)
    currency_values = s("currency")
    normalized_codes = currency_values.dropna().str.strip().str.upper() if currency_values is not None else pd.Series(dtype="string")
    invalid_codes = (~normalized_codes.str.fullmatch(r"[A-Z]{3}")).any()
    currency_codes = sorted(normalized_codes.unique())
    hints = currency_hints or {}
    symbols = {symbol for role in money for symbol in hints.get(mappings[role], ())}
    conflicting = any(SYMBOL_CURRENCIES.get(symbol) not in currency_codes
                      for symbol in symbols if symbol in SYMBOL_CURRENCIES)
    conflicting |= "$" in symbols and "INR" in currency_codes
    mixed = invalid_codes or len(currency_codes) > 1 or len(symbols) > 1 or bool(
        currency_codes and (currency_values.isna().any() or conflicting)
    )
    symbol = next(iter(symbols), "")
    currency = None
    currency_source = None
    if mixed:
        currency_source = "mixed"
    elif money and currency_codes:
        currency, currency_source = currency_codes[0], "declared"
    elif money and symbol:
        currency, currency_source = SYMBOL_CURRENCIES.get(symbol, symbol), "symbol"
    elif money:
        currency, currency_source = DEFAULT_CURRENCY, "default"

    def numeric(role):
        return s(role) if not (mixed and role in money) else None

    def total(series):
        return finite(series.sum(min_count=1)) if series is not None else None

    def distinct(role):
        series = s(role)
        return int(series.nunique()) if series is not None and series.notna().any() else None

    def ratio(first, second, scale=1):
        return finite(first / second * scale) if first is not None and second else None

    revenue, expense, cogs = (numeric(role) for role in ("revenue", "expense", "cogs"))
    profit = numeric("profit")
    profit_source = "Reported profit"
    if profit is None and revenue is not None and expense is not None:
        profit = revenue - expense
        profit_source = "Revenue minus reported expenses on rows with both values"
    pair = revenue.notna() & profit.notna() if revenue is not None and profit is not None else None
    expense_pair = revenue.notna() & expense.notna() if revenue is not None and expense is not None else None
    financial = {"revenue": revenue, "expense": expense, "profit": profit, "units": s("quantity"), "stock": s("stock"),
                 "attendance": s("attendance"), "movement": s("movement"), "spend": numeric("spend")}
    monthly = {}
    if period is not None:
        for role, series in financial.items():
            if series is not None:
                monthly[role] = series.groupby(period).sum(min_count=1) if role != "attendance" else series.groupby(period).mean()
    orders = distinct("order")
    attributed, spent = total(numeric("attributed")), total(numeric("spend"))
    sales_alias = "sales" in mappings.get("revenue", "").lower()
    order_pair = revenue.notna() & s("order").notna() if revenue is not None and s("order") is not None else None
    values = {
        "revenue": total(revenue), "sales": total(revenue) if sales_alias else None, "expense": total(expense),
        "profit": total(profit), "gross_profit": total(revenue - cogs) if revenue is not None and cogs is not None else None,
        "margin": ratio(total(profit[pair]), total(revenue[pair]), 100) if pair is not None else None,
        "expense_ratio": ratio(total(expense[expense_pair]), total(revenue[expense_pair]), 100) if expense_pair is not None else None,
        "orders": orders, "average_order": ratio(total(revenue[order_pair]), int(s("order")[order_pair].nunique())) if order_pair is not None else None,
        "customers": distinct("customer"), "employees": distinct("employee"),
        "salary": finite(numeric("salary").mean()) if numeric("salary") is not None else None,
        "attendance": finite(s("attendance").mean()) if s("attendance") is not None else None,
        "stock": total(s("stock")), "units": total(s("quantity")), "movement": total(s("movement")), "spend": spent,
        "conversion_rate": ratio(total(s("conversions")), total(s("visits")), 100),
        "cac": ratio(spent, total(s("acquired"))), "roas": ratio(attributed, spent),
    }
    latest = frame
    if date is not None and date.notna().any() and s("product") is not None:
        latest = frame.dropna(subset=[mappings["date"], mappings["product"]]).sort_values(mappings["date"]).drop_duplicates(
            subset=mappings["product"], keep="last"
        )
        if s("stock") is not None:
            values["stock"] = total(latest[mappings["stock"]])
    if s("stock") is not None and s("reorder") is not None:
        stock = latest[mappings["stock"]]
        threshold = latest[mappings["reorder"]]
        if (stock.notna() & threshold.notna()).any():
            values["low_stock"] = int(stock.lt(threshold).sum())
    customer = s("customer")
    if customer is not None and period is not None:
        sets = customer.groupby(period).agg(lambda series: set(series.dropna()))
        monthly["customers"] = sets.map(len)
        if len(sets) >= 2:
            current, previous = sets.iloc[-1], sets.iloc[-2]
            observed_before = set().union(*sets.iloc[:-1])
            values.update(new_customers=len(current - observed_before), returning_customers=len(current & observed_before))
            if sets.index[-1].ordinal - sets.index[-2].ordinal == 1 and previous:
                values.update(retention=ratio(len(current & previous), len(previous), 100),
                              customer_growth=ratio(len(current) - len(previous), len(previous), 100))
    revenue_monthly = monthly.get("revenue", pd.Series(dtype=float)).dropna()
    if len(revenue_monthly) >= 2 and revenue_monthly.index[-1].ordinal - revenue_monthly.index[-2].ordinal == 1:
        previous, current = revenue_monthly.iloc[-2:].tolist()
        values["growth"] = ratio(current - previous, abs(previous), 100)
    trends = [{"period": str(index), **{key: finite(value) for key, value in row.items()}}
              for index, row in pd.DataFrame(monthly).sort_index().iterrows()]
    groups = {}
    for dimension in ("product", "category", "region", "department", "segment", "campaign"):
        labels = s(dimension)
        if labels is None:
            continue
        measures = {key: series for key, series in financial.items() if series is not None}
        measures.update({key: s(key) for key in ("conversions", "visits") if s(key) is not None})
        table = pd.DataFrame(measures, index=frame.index).groupby(labels).sum(min_count=1)
        table["records"] = labels.groupby(labels).size()
        if dimension == "department" and s("employee") is not None:
            table["employees"] = s("employee").groupby(labels).nunique()
        if dimension in {"segment", "region"} and customer is not None:
            table["customers"] = customer.groupby(labels).nunique()
        groups[dimension] = [{"label": str(label), **{key: finite(value) for key, value in row.items()}}
                             for label, row in table.head(2_000).iterrows()]
    anomalies = []
    for role, series in monthly.items():
        if role not in {"revenue", "expense", "profit", "stock", "units", "spend"} or series.count() < 6:
            continue
        median = series.median()
        mad = (series - median).abs().median()
        threshold = 3.5 * mad / 0.6745 if mad else max(abs(median) * 0.2, 1e-8)
        for month, value in series[(series - median).abs() > threshold].items():
            anomalies.append({"metric": role, "period": str(month), "value": finite(value), "baseline": finite(median)})
    recommendations = []
    spending = monthly.get("expense", pd.Series(dtype=float)).dropna()
    if len(spending) > 1 and spending.index[-1].ordinal - spending.index[-2].ordinal == 1 and spending.iloc[-1] > spending.iloc[-2]:
        previous, current = spending.iloc[-2:].tolist()
        recommendations.append({
        "title": "Review the latest increase in expenses", "problem": "Reported expenses rose between the latest consecutive months.",
            "evidence": f"{spending.index[-2]}: {format_amount(previous, currency)}. "
                        f"{spending.index[-1]}: {format_amount(current, currency)}.",
            "explanation": "Higher expenses could reflect increased activity, timing, pricing or a one-off purchase.",
            "action": "Review month-end entries and compare expense categories and supplier charges.",
            "benefit": "Identify which cost changes warrant follow-up.", "confidence": "Moderate",
            "limitations": "The dataset shows a change in reported amounts. Potential savings have not been estimated.",
        })
    if values.get("low_stock"):
        recommendations.append({
            "title": "Review items below reorder levels", "problem": "Some stock balances are below the thresholds in the dataset.",
            "evidence": f"{values['low_stock']} reported stock positions below the mapped threshold.",
            "explanation": "Demand or replenishment lead times may affect availability.",
            "action": "Check current balances, open purchase orders and supplier lead times.",
            "benefit": "Reduce the risk of interruptions from unavailable stock.", "confidence": "Moderate",
            "limitations": "Reported stock balances depend on the latest rows available in the selected period.",
        })
    if values.get("margin") is not None and values["margin"] < 10:
        recommendations.append({
            "title": "Review profit drivers", "problem": "The reported profit margin is below 10%.",
            "evidence": f"Profit margin: {values['margin']:.1f}% on rows with comparable amounts.",
            "explanation": "Small changes in costs, prices or discounts may materially affect profit.",
            "action": "Review margins by product or category with finance before changing prices.",
            "benefit": "Find drivers of weak margins and prioritize investigation.", "confidence": "Moderate",
            "limitations": "10% is a review trigger and may differ from the company's objectives or industry norms.",
        })
    if pair is not None and s("product") is not None and values.get("margin") is not None:
        paired = pd.DataFrame({"revenue": revenue[pair], "profit": profit[pair]}).groupby(s("product")).sum(min_count=1)
        paired = paired.loc[paired.revenue.gt(0)]
        if len(paired) >= 2:
            lead = paired.revenue.idxmax()
            leader = paired.loc[lead]
            margin = 100 * leader.profit / leader.revenue
            if margin < values["margin"] - 5:
                recommendations.append({
                    "title": "Review the margin of the highest-revenue product",
                    "problem": "The leading product by comparable revenue has a margin below the overall margin.",
                    "evidence": f"{lead}: {margin:.1f}% margin. Overall comparable margin: {values['margin']:.1f}%.",
                    "explanation": "A strong revenue contribution can coincide with higher costs or heavier discounting.",
                    "action": "Compare realized pricing, discounts and unit costs for this product.",
                    "benefit": "Prioritize margin improvement where revenue concentration is highest.",
                    "confidence": "Moderate",
                    "limitations": "This uses rows with both revenue and profit. A margin gap does not establish its cause.",
                })
    if values.get("retention") is not None and values["retention"] < 60:
        recommendations.append({
            "title": "Review recent repeat purchasing",
            "problem": "Fewer than 60% of previously active customers appeared in the latest month.",
            "evidence": f"Observed consecutive-month retention: {values['retention']:.1f}%.",
            "explanation": "Purchase cycles, seasonality and reporting coverage may affect observed retention.",
            "action": "Compare the last two customer cohorts and check whether transaction coverage is complete.",
            "benefit": "Identify customer groups that may benefit from retention outreach.",
            "confidence": "Moderate",
            "limitations": "This measures repeat activity across two observed months. The trigger is a review threshold.",
        })
    forecasts = {role: forecast(monthly[role]) for role in ("revenue", "expense", "profit", "units") if role in monthly}
    if sales_alias and "revenue" in forecasts:
        forecasts["sales"] = forecasts["revenue"]
    return {"metrics": {key: {"label": title, "value": values.get(key),
                              "reason": "" if values.get(key) is not None else ("Mixed or incomplete currency codes." if mixed and key in CURRENCY_METRICS else MISSING)}
                        for key, title in METRICS.items()},
            "trends": trends, "groups": groups, "forecasts": forecasts, "anomalies": anomalies[:100],
            "recommendations": recommendations, "churn": churn_model(frame, mappings) if not mixed else {"status": "insufficient", "reason": "Resolve mixed currencies before scoring churn."},
            "currency": currency, "currency_source": currency_source,
            "numeric_columns": numeric_profiles(frame, mappings, hints),
            "rows": len(frame), "limitations": LIMITATIONS
            + (["Financial amounts without a currency are treated as Indian rupees (INR)."] if currency_source == "default" else [])
            + ([profit_source + "."] if profit is not None else [])}
