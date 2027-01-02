from __future__ import annotations

from app.services.analytics import route_movements
from app.services.ranking import cheapest, deal_band, fastest, price_distribution


def build_explanation(runtime) -> dict:
    search = runtime.search or {}
    ranking = runtime.ranking or {}
    surge = runtime.surge or {}
    offers = search.get("offers") or []
    pick = ranking.get("pick")
    dist = price_distribution(offers) if offers else None
    cheap = cheapest(offers)
    fast = fastest(offers)
    bullets = []

    if runtime.error:
        return {
            "title": "Why the agent stopped",
            "grounded": True,
            "bullets": [runtime.error.get("message", "The request could not be completed.")],
            "pick": None,
        }

    if not pick:
        bullets.append("I don't have saved data for that.")
        bullets.append(
            search.get("warning")
            or "No eligible fare observations were returned for these criteria. No price was invented."
        )
        return {
            "title": "Why the agent chose this for you",
            "grounded": True,
            "bullets": bullets,
            "pick": None,
            "distribution": dist,
        }

    weights = pick.get("weights") or runtime.weights
    bullets.append(
        "Best Value score uses cost_score = "
        f"{weights['price']:.2f}·P + {weights['duration']:.2f}·D + {weights['stops']:.2f}·S. "
        f"This offer scored {pick['cost_score']:.3f} "
        f"(P={pick['norm_price']:.3f}, D={pick['norm_duration']:.3f}, S={pick['norm_stops']:.3f}). "
        "Lower is better."
    )

    if dist:
        saved_vs_median = dist["median"] - pick["price_pkr"]
        saved_vs_max = dist["max"] - pick["price_pkr"]
        bullets.append(
            f"The recommended fare is PKR {pick['price_pkr']:,}, which is "
            f"PKR {saved_vs_median:,.0f} versus the route-window median of PKR {dist['median']:,.0f} "
            f"and PKR {saved_vs_max:,.0f} versus the most expensive returned option of PKR {dist['max']:,.0f}."
        )
        band = deal_band(pick["price_pkr"], dist)
        bullets.append(
            f"Deal Radar places this fare in the {band} band of the returned set "
            f"(min PKR {dist['min']:,.0f}, 25th PKR {dist['p25']:,.0f}, median PKR {dist['median']:,.0f}, "
            f"75th PKR {dist['p75']:,.0f}, max PKR {dist['max']:,.0f})."
        )

    if cheap and cheap["offer_id"] != pick["offer_id"]:
        bullets.append(
            f"The cheapest returned fare is PKR {cheap['price_pkr']:,} on {cheap['airline']} "
            f"({cheap['duration_minutes']} min, {cheap['stops']} stop(s)). "
            f"The agent pick costs PKR {pick['price_pkr'] - cheap['price_pkr']:,} more and is not labeled cheapest."
        )
    elif cheap:
        bullets.append(
            f"This pick is also the lowest returned fare at PKR {cheap['price_pkr']:,}."
        )

    vot = ranking.get("value_of_time_pick")
    if vot and fast:
        bullets.append(
            f"Value-of-time effective cost = fare + extra hours versus the fastest returned flight "
            f"({fast['duration_minutes']} min) × PKR {runtime.hourly_rate_pkr:,.0f}/hr. "
            f"This pick: {pick['duration_minutes']} min, {pick['stops']} stop(s), "
            f"effective cost PKR {vot['effective_cost_pkr']:,.0f}."
        )

    kpis = (surge or {}).get("kpis") or {}
    if kpis.get("min_surge_28_to_3_pct") is not None:
        bullets.append(
            f"Booking-window surge on {search.get('route')}: lowest observed fare changed "
            f"{kpis['min_surge_28_to_3_pct']:+.1f}% from 28 days out to 3 days out."
        )
    elif kpis.get("min_surge_28_to_7_pct") is not None:
        bullets.append(
            f"Booking-window surge on {search.get('route')}: lowest observed fare changed "
            f"{kpis['min_surge_28_to_7_pct']:+.1f}% from 28 days out to 7 days out. "
            "A 3-day observation is not present in the snapshot for this corridor."
        )
    if surge.get("takeaway"):
        bullets.append(surge["takeaway"])

    movements = route_movements(search.get("origin", ""), search.get("destination", ""))
    if movements and movements.get("movements"):
        airline_bits = ", ".join(
            f"{name} {count}" for name, count in list((movements.get("airlines") or {}).items())[:5]
        )
        bullets.append(
            f"CAA departure-sheet frequency for {movements['route']} "
            f"(Mar 2024–Jun 2025): {movements['movements']} recorded movements"
            + (f" ({airline_bits})." if airline_bits else ".")
        )

    bullets.append(
        f"Source: {pick.get('source_label')} · retrieved {pick.get('retrieved_at')} · "
        f"{pick.get('currency')} · {pick.get('stops')} stop(s) · {pick.get('duration_text')} · "
        f"departs {pick.get('departure_date')} {pick.get('dep_time')}."
    )

    compare = runtime.compare_search
    if compare and compare.get("offers"):
        other_min = min(o["price_pkr"] for o in compare["offers"])
        this_min = min(o["price_pkr"] for o in offers) if offers else None
        if this_min is not None:
            bullets.append(
                f"Comparison corridor {compare['route']} at the same booking window: "
                f"lowest observed fare PKR {other_min:,} versus PKR {this_min:,} on {search.get('route')}."
            )

    return {
        "title": "Why the agent chose this for you",
        "grounded": True,
        "formula": "cost_score = w_p * P + w_d * D + w_s * S",
        "weights": weights,
        "cost_score": pick.get("cost_score"),
        "normalized": {
            "P": pick.get("norm_price"),
            "D": pick.get("norm_duration"),
            "S": pick.get("norm_stops"),
        },
        "saved_vs_median_pkr": None if not dist else round(dist["median"] - pick["price_pkr"], 2),
        "saved_vs_max_pkr": None if not dist else round(dist["max"] - pick["price_pkr"], 2),
        "value_of_time": vot,
        "deal_band": None if not dist else deal_band(pick["price_pkr"], dist),
        "distribution": dist,
        "surge_kpis": kpis,
        "bullets": bullets,
        "pick": pick,
        "cheapest": cheap,
        "fastest": fast,
    }
