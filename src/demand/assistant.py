"""Question-answering assistant over the demand tables.

Guardrail: the assistant can only call 6 approved, read-only tools. An LLM (optional) may choose the tool and its
arguments, but the numbers in every answer come from the tool result, never from the LLM. Questions outside the
tools get a clear "I can't answer that" instead of a guess.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

import pandas as pd

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}


@dataclass
class Answer:
    tool: str | None
    args: dict
    text: str
    rows: list[dict]


class DemandAssistant:
    def __init__(self, hourly: pd.DataFrame, forecast: pd.DataFrame | None = None, llm: Callable[[str], str] | None = None):
        self.h = hourly.assign(ts=pd.to_datetime(hourly["ts"]))
        self.f = None if forecast is None else forecast.assign(ts=pd.to_datetime(forecast["ts"]))
        self.llm = llm
        self.tools = {"daily_peak": self.daily_peak, "week_peak": self.week_peak, "monthly_summary": self.monthly_summary,
                      "forecast_for_day": self.forecast_for_day, "busiest_days": self.busiest_days,
                      "data_coverage": self.data_coverage}

    # ---------- approved tools (read-only) ----------
    def _day(self, d: date) -> pd.DataFrame:
        return self.h[self.h["ts"].dt.date == d]

    def daily_peak(self, day: str) -> Answer:
        d = date.fromisoformat(day)
        x = self._day(d)
        if x.empty:
            return Answer("daily_peak", {"day": day}, f"No data for {day}.", [])
        r = x.loc[x["ontario_mw"].idxmax()]
        return Answer("daily_peak", {"day": day},
                      f"Peak Ontario demand on {day} was {r['ontario_mw']:,.0f} MW in the hour ending {r['ts'].hour + 1}:00 EST.",
                      [{"ts": str(r["ts"]), "ontario_mw": float(r["ontario_mw"])}])

    def week_peak(self, start: str) -> Answer:
        d = date.fromisoformat(start)
        x = self.h[(self.h["ts"].dt.date >= d) & (self.h["ts"].dt.date < d + timedelta(days=7))]
        if x.empty:
            return Answer("week_peak", {"start": start}, f"No data for the week starting {start}.", [])
        r = x.loc[x["ontario_mw"].idxmax()]
        return Answer("week_peak", {"start": start},
                      f"For the week starting {start}, the peak was {r['ontario_mw']:,.0f} MW on {r['ts']:%A %Y-%m-%d}, "
                      f"hour ending {r['ts'].hour + 1}:00 EST.", [{"ts": str(r["ts"]), "ontario_mw": float(r["ontario_mw"])}])

    def monthly_summary(self, year: int, month: int) -> Answer:
        x = self.h[(self.h["ts"].dt.year == year) & (self.h["ts"].dt.month == month)]
        if x.empty:
            return Answer("monthly_summary", {"year": year, "month": month}, f"No data for {year}-{month:02d}.", [])
        r = {"avg_mw": float(x["ontario_mw"].mean()), "peak_mw": float(x["ontario_mw"].max()),
             "energy_gwh": float(x["ontario_mw"].sum() / 1000)}
        return Answer("monthly_summary", {"year": year, "month": month},
                      f"In {year}-{month:02d}, Ontario demand averaged {r['avg_mw']:,.0f} MW, peaked at {r['peak_mw']:,.0f} MW, "
                      f"and totalled {r['energy_gwh']:,.0f} GWh.", [r])

    def forecast_for_day(self, day: str) -> Answer:
        if self.f is None:
            return Answer("forecast_for_day", {"day": day}, "No forecast table is loaded.", [])
        x = self.f[self.f["ts"].dt.date == date.fromisoformat(day)]
        if x.empty:
            return Answer("forecast_for_day", {"day": day}, f"There is no forecast for {day}.", [])
        r = x.loc[x["forecast_mw"].idxmax()]
        return Answer("forecast_for_day", {"day": day},
                      f"Forecast for {day}: peak {r['forecast_mw']:,.0f} MW in the hour ending {r['ts'].hour + 1}:00 EST; "
                      f"daily average {x['forecast_mw'].mean():,.0f} MW.", x.to_dict("records"))

    def busiest_days(self, year: int, n: int = 5) -> Answer:
        x = self.h[self.h["ts"].dt.year == year]
        if x.empty:
            return Answer("busiest_days", {"year": year, "n": n}, f"No data for {year}.", [])
        top = x.groupby(x["ts"].dt.date)["ontario_mw"].max().nlargest(min(n, 10))
        lines = "; ".join(f"{d} ({v:,.0f} MW)" for d, v in top.items())
        return Answer("busiest_days", {"year": year, "n": n}, f"Top {len(top)} peak days in {year}: {lines}.",
                      [{"day": str(d), "peak_mw": float(v)} for d, v in top.items()])

    def data_coverage(self) -> Answer:
        return Answer("data_coverage", {}, f"The data covers {self.h['ts'].min():%Y-%m-%d} to {self.h['ts'].max():%Y-%m-%d %H:00} "
                      f"({len(self.h):,} hours).", [])

    # ---------- routing ----------
    def route(self, q: str) -> tuple[str | None, dict]:
        """Deterministic parser; used on its own, or to check the LLM's choice."""
        ql = q.lower()
        iso = re.search(r"(\d{4}-\d{2}-\d{2})", ql)
        year = re.search(r"\b(20\d{2})\b", ql)
        month = next((v for k, v in MONTHS.items() if k in ql), None)
        if "forecast" in ql or "tomorrow" in ql or "predict" in ql:
            if iso:
                return "forecast_for_day", {"day": iso.group(1)}
            if self.f is not None:
                return "forecast_for_day", {"day": str(self.f["ts"].min().date())}
        if "week" in ql and iso:
            return "week_peak", {"start": iso.group(1)}
        if iso:
            return "daily_peak", {"day": iso.group(1)}
        if ("busiest" in ql or "highest" in ql or "top" in ql) and year and not month:
            n = re.search(r"top (\d+)", ql)
            return "busiest_days", {"year": int(year.group(1)), "n": int(n.group(1)) if n else 5}
        if month and year:
            return "monthly_summary", {"year": int(year.group(1)), "month": month}
        if "cover" in ql or "range" in ql or "how much data" in ql:
            return "data_coverage", {}
        return None, {}

    def _llm_route(self, q: str) -> tuple[str | None, dict]:
        prompt = ("Pick one tool for the question and reply with JSON only: {\"tool\": name or null, \"args\": {...}}.\n"
                  "Tools: daily_peak(day: YYYY-MM-DD); week_peak(start: YYYY-MM-DD); monthly_summary(year: int, month: int); "
                  "forecast_for_day(day: YYYY-MM-DD); busiest_days(year: int, n: int<=10); data_coverage().\n"
                  f"If no tool fits, tool is null.\nQuestion: {q}")
        try:
            raw = self.llm(prompt)
            obj = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
            tool, args = obj.get("tool"), obj.get("args") or {}
            if tool is None:
                return None, {}
            if tool not in self.tools:
                return "__rejected__", {"reason": f"unknown tool {tool!r}"}
            return tool, args
        except Exception as e:  # malformed output falls back to the parser
            return "__fallback__", {"reason": str(e)[:80]}

    def ask(self, q: str) -> Answer:
        tool, args = (self._llm_route(q) if self.llm else (None, {}))
        if tool in (None, "__rejected__", "__fallback__") or not self.llm:
            tool, args = self.route(q)
        if tool is None:
            return Answer(None, {}, "I can only answer questions about Ontario demand peaks, monthly summaries, "
                                    "busiest days, data coverage and the forecast. Try: 'What was the peak on 2025-07-15?'", [])
        try:
            return self.tools[tool](**args)
        except (TypeError, ValueError) as e:
            return Answer(tool, args, f"I couldn't run that question ({e}). Please use dates like 2025-07-15.", [])
