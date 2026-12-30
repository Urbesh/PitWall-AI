"""Lesson 18. Censored stint lengths and soft penalties for historical replay."""
from dataclasses import replace
import numpy as np
import pandas as pd

from pitwall.evaluation.backtest import RACES, inputs, observations, costs, reveal
from pitwall.paths import DATA, REPORTS
from pitwall.models.conditions import design
from pitwall.strategy.hybrid import Settings, plans
from pitwall.data.race_data import timing
from pitwall.models.walk_forward import DEVELOPMENT

HOLDOUT = {9598: ("Baku",51), 9606: ("Singapore",62)}
GRID = (0.0, .25, .5, 1., 2., 4.)
COMPOUNDS = ("SOFT", "MEDIUM", "HARD")


def stint_sample():
    """A contiguous next stint confirms a change. Last observations are censored."""
    d = pd.concat([timing(s,"stints") for s in DEVELOPMENT],ignore_index=True)
    keys = ["session_key","driver_number"]
    d = d.sort_values(keys+["lap_start"])
    next_start = d.groupby(keys).lap_start.shift(-1)
    d["event"] = next_start.eq(d.lap_end + 1)
    d["entry"] = d.tyre_age_at_start.astype(int)
    d["exit"] = d.entry + d.lap_end - d.lap_start + 1
    return d[d.compound.isin(COMPOUNDS) & (d.exit > d.entry)].copy()


def survival(sample):
    """Product-limit curve with delayed entry for used tyres."""
    records = []
    for name, group in sample.groupby("compound"):
        prob = 1.0
        for age in range(1, int(group.exit.max()) + 1):
            risk = ((group.entry < age) & (group.exit >= age)).sum()
            ends = group.exit == age
            changes = (ends & group.event).sum()
            if risk:
                prob *= 1 - changes/risk
            records.append(dict(compound=name,age=age,at_risk=risk,changes=changes,
                                censored=(ends & ~group.event).sum(),survival=prob))
    return pd.DataFrame(records)


def pace_sample():
    """Chance of losing at most 1 s over five laps, given a clean same-set window."""
    cols = ["session_key","compound","age","change"]
    p = pd.concat([pd.read_csv(DATA/f,usecols=cols) for f in
                   ("condition_features.csv","conditions_barcelona.csv")])
    if set(p.session_key) != set(DEVELOPMENT):
        raise ValueError("Unexpected training race")
    p["band"] = (p.age.astype(int)//5)*5
    p["steady"] = p.change <= 1.0
    return p.groupby(["compound","band"]).steady.agg(["size","mean"]).reset_index()


def penalty_prefix(curves, pace, limit=150):
    """Cumulative penalty weights. A tuning coefficient converts these to seconds."""
    values = {}
    for name in COMPOUNDS:
        c = curves[(curves.compound==name) & (curves.at_risk>=10)].set_index("age")
        p = pace[(pace.compound==name) & (pace["size"]>=20)].set_index("band")
        # Carry the last supported estimate forward. No claim of tail precision.
        ages = np.arange(limit)
        s = c.survival.reindex(ages).ffill().fillna(1.).to_numpy()
        steady = p["mean"].reindex(ages).ffill().fillna(1.).to_numpy()
        weight = (1-s)**2 * (1 + (1-steady))
        values[name] = np.r_[0.,weight.cumsum()]
    return values


def penalty(plan, lap, age, prefix):
    """Score future laps only. The current lap has already been completed."""
    total = 0.
    for i,(name,end) in enumerate(plan):
        start_age = age+1 if i==0 else 0
        total += prefix[name][start_age+end-lap] - prefix[name][start_age]
        lap = end
    return total


def choices(rows, biases, model, prefix):
    deltas = model.predict(design(rows,"Traffic"))
    records = []
    for r, delta in zip(rows.itertuples(), deltas):
        old = Settings(finish=r.finish)
        flexible = replace(old, tyres=tuple(replace(t,max_laps=150) for t in old.tyres))
        caps = {t.name:t.max_laps for t in old.tyres}
        state = pd.DataFrame([dict(compound=r.compound,age=r.age,lap_number=r.lap_number)])
        options = []
        for plan in plans(state,flexible):
            if r.distinct < 2 and len({t for t,_ in plan}) < 2:
                continue
            _, expected = costs(r,plan,delta,biases[r.compound],old)
            within = all(end-start+(int(r.age)+1 if i==0 else 0) <= caps[name]
                         for i,((name,end),start) in enumerate(zip(plan,[r.lap_number]+[n for _,n in plan[:-1]])))
            options.append((plan,expected,penalty(plan,r.lap_number,int(r.age),prefix),within))
        if not options:
            raise ValueError("No continuation under relaxed assumptions")
        fixed = [o for o in options if o[3]]
        record = dict(race=r.race,driver=r.driver_number,lap=r.lap_number,compound=r.compound,
                      age=r.age,current_s=r.lap_duration,prediction_s=r.lap_duration+delta,
                      feasible=len(options),fixed_feasible=len(fixed))
        def next_box(o):
            return o[0][0][1] if len(o[0])>1 else np.nan
        record["fixed"] = next_box(min(fixed,key=lambda o:o[1])) if fixed else np.nan
        for scale in GRID:
            best = min(options,key=lambda o:o[1]+scale*o[2])
            record[str(scale)] = next_box(best)
        records.append(record)
    return pd.DataFrame(records)


def replay(schedule, prefix, inputs_tuple):
    typical, biases, model = inputs_tuple
    blocks = []
    for session in schedule:
        rows,laps,periods = observations(session,typical,schedule)
        locked = choices(rows,biases,model,prefix)
        # Reuse Lesson 17's outcome checks. Its legacy columns are discarded.
        view = locked.assign(tyre_box=locked.fixed,hybrid_box=locked.fixed)
        observed = reveal(session,view,laps,periods)
        blocks.append(locked.join(observed[["decision_scored","actual_soon","actual_box","pace_status","target_s"]]))
    return pd.concat(blocks,ignore_index=True)


def metrics(rows, key, shared=True):
    d = rows[rows.decision_scored]
    if shared or key == "fixed":
        d = d[d.fixed_feasible>0]
    actual = d.actual_soon
    box = d[key] <= d.lap + 5
    tp, fp = int((box & actual).sum()), int((box & ~actual).sum())
    fn, tn = int((~box & actual).sum()), int((~box & ~actual).sum())
    return dict(n=len(d), tp=tp, fp=fp, fn=fn, tn=tn,
                precision=tp/(tp+fp) if tp+fp else np.nan,
                recall=tp/(tp+fn) if tp+fn else np.nan,
                f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else np.nan,
                agreement=(tp+tn)/len(d))


def calibrate(rows):
    if not set(rows.race).issubset({name for name,_ in RACES.values()}):
        raise ValueError("Calibration accepts only the three Lesson 17 races")
    return pd.DataFrame([dict(scale=s,**metrics(rows,str(s))) for s in GRID]).set_index("scale")


def plot_results(curves,report):
    import matplotlib.pyplot as plt
    fig,(ax,bars) = plt.subplots(1,2,figsize=(11,4.2),layout="constrained")
    for name,color in zip(COMPOUNDS,["#be4338","#ba7900","#275b87"]):
        group = curves[curves.compound==name]
        supported = group[group.at_risk>=10]
        ax.step(supported.age,100*supported.survival,where="post",color=color,lw=2.3,label=name)
    ax.set(xlabel="Completed tyre age (laps)",ylabel="Estimated continuation (%)",ylim=(0,103))
    ax.set_title("Stints still in use   /   Eight earlier races",loc="left",weight="bold")
    ax.legend(frameon=False)
    ax.grid(axis="y",alpha=.2)
    chart = report.pivot(index="race",columns="method",values="f1").loc[
        ["Calibration","Baku","Singapore","Held out"],["Fixed","No cap","Adaptive"]]
    chart.plot.bar(ax=bars,rot=0,width=.8,color=["#617489","#caa168","#00796b"])
    bars.set(xlabel="",ylabel="Pit-call F1 score",ylim=(0,.58))
    bars.set_title("Agreement with team pit calls",loc="left",weight="bold")
    bars.legend(ncol=3,fontsize=8,frameon=False)
    for a in [ax,bars]:
        a.spines[["top","right"]].set_visible(False)
    fig.savefig(REPORTS/"charts"/"lifespan.png",dpi=140)
    return fig



def run():
    sample = stint_sample()
    curves, pace = survival(sample), pace_sample()
    prefix = penalty_prefix(curves,pace)
    params = inputs()
    dev = replay(RACES,prefix,params)
    scores = calibrate(dev)
    scale = float(scores.f1.idxmax())
    print(sample.groupby("compound").event.agg(["size","sum"]))
    print(scores.round(4).to_string(), "selected", scale, flush=True)
    test = replay(HOLDOUT,prefix,params)
    report = pd.DataFrame([dict(race=name,method=method,**metrics(d,key))
        for name,d in [("Calibration",dev),*test.groupby("race"),("Held out",test)]
        for method,key in [("Fixed","fixed"),("No cap","0.0"),("Adaptive",str(scale))]])
    print(report.round(4).to_string(index=False))
    print(test.groupby("race").fixed_feasible.agg(["size","min"]))
    for name,frame in [("survival",curves),("pace_bands",pace),("lifespan_scores",report),
                       ("lifespan_calls",pd.concat([dev,test]).assign(adaptive=lambda d:d[str(scale)]))]:
        frame.to_csv(DATA/f"{name}.csv",index=False)
    scores.to_csv(DATA/"lifespan_grid.csv")
    coverage = pd.DataFrame([dict(method=key, **metrics(test,key,shared=False))
                             for key in ["fixed","0.0",str(scale)]])
    coverage.to_csv(DATA/"lifespan_coverage.csv", index=False)
    plot_results(curves,report)
    return curves,report


if __name__=="__main__":
    run()

