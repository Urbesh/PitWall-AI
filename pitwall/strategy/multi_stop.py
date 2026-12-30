"""Lesson 13. Exact multi-stop search under an illustrative dry-race model."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, product

import pandas as pd

from pitwall.paths import DATA, REPORTS


@dataclass(frozen=True)
class Tyre:
    name: str
    fresh_ms: int
    wear_ms: int
    max_laps: int
    sets: int


@dataclass(frozen=True)
class Race:
    laps: int
    tyres: tuple[Tyre, ...]
    pit_ms: int
    min_stint: int = 1
    min_compounds: int = 2
    overrides: tuple[tuple[int, int], ...] = ()

    def __post_init__(self):
        counts = (self.laps, self.min_stint, self.min_compounds, self.pit_ms)
        if any(type(x) is not int for x in counts):
            raise ValueError("Race counts and milliseconds must be integers")
        if any(type(x) is not int for t in self.tyres for x in
               (t.max_laps, t.sets, t.fresh_ms, t.wear_ms)):
            raise ValueError("Tyre settings must be integers")
        if len(dict(self.overrides)) != len(self.overrides) or any(
                type(x) is not int for pair in self.overrides for x in pair):
            raise ValueError("Use one integer pit cost per lap")
        if self.laps < 1 or self.min_stint < 1 or self.min_compounds < 1 or self.pit_ms < 0:
            raise ValueError("Invalid race settings")
        if len({t.name for t in self.tyres}) != len(self.tyres):
            raise ValueError("Use one entry per compound")
        if any(t.max_laps < 1 or t.sets < 0 or t.fresh_ms <= 0 or t.wear_ms < 0 for t in self.tyres):
            raise ValueError("Invalid tyre settings")
        if any(n < 1 or n >= self.laps or cost < 0 for n, cost in self.overrides):
            raise ValueError("Invalid pit override")

    def pit_cost(self, lap):
        if lap == self.laps:
            return 0
        return dict(self.overrides).get(lap, self.pit_ms)


def bahrain():
    costs = pd.read_csv(DATA / "pit_control_circuits.csv")
    seconds = costs.query("race == 'Bahrain' and mode == 'GREEN'")["median"].item()
    return Race(57, (Tyre("SOFT", 96150, 145, 21, 2),
                     Tyre("MEDIUM", 96550, 100, 29, 2),
                     Tyre("HARD", 97000, 65, 36, 2)), round(seconds * 1000), min_stint=5)


def stint_ms(tyre, length):
    # Sum fresh + age * wear for ages 0 through length-1.
    return length * tyre.fresh_ms + tyre.wear_ms * length * (length-1) // 2


@dataclass(frozen=True)
class Result:
    total_ms: int
    plan: tuple  # (compound, last lap) for each stint, including the finish
    feasible: int
    ties: int


def optimise(race, stops):
    """Find the fastest plan with exactly this many stops, counting all ties."""
    if type(stops) is not int or stops < 0:
        raise ValueError("Stops must be a nonnegative integer")
    stock = tuple(t.sets for t in race.tyres)

    @lru_cache(None)
    def solve(done, remaining, left):
        if left == 0:
            distinct = sum(a != b for a, b in zip(stock, remaining))
            if done == race.laps and distinct >= race.min_compounds:
                return Result(0, (), 1, 1)
            return None

        best, count, ties = None, 0, 0
        for i, tyre in enumerate(race.tyres):
            if remaining[i] == 0:
                continue
            after = list(remaining)
            after[i] -= 1
            # Reserve enough laps for every later stint.
            limit = min(tyre.max_laps, race.laps - done - (left-1)*race.min_stint)
            low = race.laps-done if left == 1 else race.min_stint
            for length in range(max(low, race.min_stint), limit+1):
                end = done + length
                tail = solve(end, tuple(after), left-1)
                if tail is None:
                    continue
                count += tail.feasible
                cost = stint_ms(tyre, length) + race.pit_cost(end) + tail.total_ms
                plan = ((tyre.name, end),) + tail.plan
                if best is None or cost < best[0]:
                    best, ties = (cost, plan), tail.ties
                elif cost == best[0]:
                    ties += tail.ties
        return None if best is None else Result(*best, count, ties)

    return solve(0, stock, stops+1)


def replay(race, plan):
    """Independent, lap-by-lap check with the stop charged on the entry lap."""
    tyres = {t.name:t for t in race.tyres}
    used, rows = {}, []
    elapsed = done = 0
    for name, end in plan:
        if name not in tyres or type(end) is not int:
            raise ValueError("Unknown tyre or invalid end lap")
        t = tyres[name]
        used[name] = used.get(name, 0) + 1
        if used[name] > t.sets or not race.min_stint <= end-done <= t.max_laps or end > race.laps:
            raise ValueError("Invalid stint or inventory")
        for age, lap in enumerate(range(done+1, end+1)):
            drive = t.fresh_ms + age*t.wear_ms
            pit = race.pit_cost(lap) if lap == end else 0
            elapsed += drive + pit
            rows.append(dict(lap=lap, compound=name, age=age, driving_s=drive/1000,
                             pit_s=pit/1000, elapsed_ms=elapsed))
        done = end
    if done != race.laps or len(used) < race.min_compounds:
        raise ValueError("Incomplete race or insufficient compounds")
    return pd.DataFrame(rows)


def brute_force(race, stops):
    """Teaching reference for tiny races only. Score every possible plan."""
    for pits in combinations(range(1, race.laps), stops):
        for names in product([t.name for t in race.tyres], repeat=stops+1):
            plan = tuple(zip(names, (*pits, race.laps)))
            try:
                laps = replay(race, plan)
            except ValueError:
                continue
            yield plan, int(laps.elapsed_ms.iloc[-1])


def compare(race, counts=(1,2,3)):
    records, traces = [], []
    for stops in counts:
        result = optimise(race, stops)
        if result is None:
            continue
        trace = replay(race, result.plan)
        if trace.elapsed_ms.iloc[-1] != result.total_ms:
            raise RuntimeError("Replay disagrees with optimiser")
        traces.append(trace.assign(stops=stops))
        records.append(dict(stops=stops, tyres=" / ".join(t for t,n in result.plan),
                            pit_laps=", ".join(str(n) for t,n in result.plan[:-1]),
                            total_s=result.total_ms/1000, feasible=result.feasible, ties=result.ties))
    if not records:
        raise ValueError("No feasible strategies")
    table = pd.DataFrame(records)
    table["gap_s"] = (table.total_s - table.total_s.min()).round(3)
    return table, pd.concat(traces, ignore_index=True)


def plot_plans(race, table, traces):
    import matplotlib.pyplot as plt
    colors = {"SOFT":"#be3c35","MEDIUM":"#efbb42","HARD":"#ced9e4"}
    fig, (ax, lower) = plt.subplots(2,1,figsize=(10,5.8),layout="constrained",
                                   gridspec_kw={"height_ratios":[1,1.35]})
    for row in table.itertuples():
        group = traces[traces.stops == row.stops]
        start = 0
        for end in group.loc[(group.pit_s > 0) | (group.lap == race.laps),"lap"]:
            name = group.loc[group.lap == end, "compound"].item()
            ax.barh(row.stops,end-start,left=start,color=colors[name],height=.63,edgecolor="white")
            ax.text((start+end)/2,row.stops,f"{name}   {start+1}–{end}",ha="center",va="center",
                    fontsize=9,color="white" if name=="SOFT" else "#122431",weight="bold")
            start=end

    ax.set_yticks(table.stops, [f"{n} stop" + ("s" if n>1 else "") for n in table.stops])
    ax.set_xlim(0,race.laps)
    ax.invert_yaxis()
    ax.set_xticks([])
    ax.set_title("Bahrain   /   One optimal plan per stop count",loc="left",weight="bold")

    for row,color in zip(table.itertuples(),["#355980","#008269","#a5502b"]):
        costs = pd.Series(range(14,33))
        times = row.total_s + row.stops*(costs-race.pit_ms/1000)
        lower.plot(costs,times-table.total_s.min(),lw=2.4,color=color,label=f"{row.stops} stop"+("s" if row.stops>1 else ""))
    lower.axvline(race.pit_ms/1000,color="#555",ls="--",label="Bahrain estimate")
    lower.set(xlabel="Assumed cost per stop (seconds)",ylabel="Time relative to baseline\nwinner (seconds)")
    lower.legend(ncol=2,fontsize=9)
    lower.grid(axis="y",alpha=.2)
    for axis in (ax,lower):
        axis.spines[["top","right","left"]].set_visible(False)
    fig.savefig(REPORTS / "charts" / "multi_stop.png",dpi=145)
    return fig



if __name__ == "__main__":
    table, traces = compare(bahrain())
    print(table.to_string(index=False))
    plot_plans(bahrain(), table, traces)
    table.to_csv(DATA / "multi_stop.csv", index=False)
    traces.to_csv(DATA / "multi_stop_laps.csv", index=False)

