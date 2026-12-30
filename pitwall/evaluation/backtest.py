"""Lesson 17. Frozen-model evaluation at predetermined race checkpoints."""


import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from pitwall.paths import DATA, REPORTS, MODEL
from pitwall.models.conditions import add_history, attach, design
from pitwall.strategy.hybrid import Settings, plans, HORIZON
from pitwall.strategy.multi_stop import stint_ms
from pitwall.data.race_control import intervals, label_windows
from pitwall.data.race_data import timing
from pitwall.models.walk_forward import DEVELOPMENT

RACES = {9550: ("Austria", 71), 9566: ("Hungary", 70), 9590: ("Monza", 53)}
CHECKS = (28, 23, 18, 13, 8)


def inputs():
    history = pd.concat([timing(s, "stints") for s in DEVELOPMENT])
    typical = (history.lap_end-history.lap_start+1).groupby(history.compound).median()
    residuals = pd.read_csv(DATA/"hybrid_errors.csv").groupby("compound").error_s.mean()
    model = XGBRegressor()
    model.load_model(bytearray((MODEL).read_bytes()))
    return typical, residuals, model


def observations(session, typical, schedule=RACES):
    """Each row uses only readings through its own finish timestamp."""
    name, finish = schedule[session]
    laps = timing(session, "laps").copy()
    laps["start"] = pd.to_datetime(laps.date_start, utc=True, format="mixed")
    laps["end"] = laps.start + pd.to_timedelta(laps.lap_duration,unit="s")
    events = timing(session, "race_control")
    periods = intervals(events, laps.end.max())
    laps = label_windows(laps, periods)
    # Use the last set that had started. Never use the future stint end.
    stints = timing(session, "stints")[["driver_number","lap_start","compound","tyre_age_at_start"]].copy()
    stints = stints.sort_values("lap_start")
    stints["distinct"] = (~stints.duplicated(["driver_number","compound"])).groupby(stints.driver_number).cumsum()
    laps = pd.merge_asof(laps.sort_values("lap_number"), stints, by="driver_number",
                         left_on="lap_number", right_on="lap_start", direction="backward")
    laps["age"] = laps.tyre_age_at_start + laps.lap_number - laps.lap_start
    # The car entering the pits is observable to the team at that crossing.
    stops = timing(session, "pit")
    laps["entering"] = pd.MultiIndex.from_frame(laps[["driver_number","lap_number"]]).isin(
        pd.MultiIndex.from_frame(stops[["driver_number","lap_number"]]))
    rows = laps[laps.lap_number.isin([finish-n for n in CHECKS])].copy()
    rows = rows[(rows.status=="CLEAR") & ~rows.entering & ~rows.is_pit_out_lap
                & (rows.lap_number > rows.lap_start+1) & rows.compound.isin(typical.index)
                & rows.lap_duration.gt(0) & rows.age.notna()].copy()
    rows["decision"] = rows.end
    rows = add_history(rows, laps)
    rows["progress"] = rows.lap_number / finish
    rows["relative_age"] = rows.age / rows.compound.map(typical)
    rows = attach(rows,timing(session,"intervals"),["interval"],"gap_at",15,"driver_number")
    gap = pd.to_numeric(rows.interval, errors="coerce")
    rows["gap_s"] = gap.where(gap>0)
    rows["close_ahead"] = rows.gap_s.le(1).astype(float).where(rows.gap_s.notna())
    return rows.assign(race=name, finish=finish), laps, periods


def costs(row, plan, delta, bias, cfg):
    """Analytical mean of Lesson 16's additive uncertainty model."""
    tyres = {t.name:t for t in cfg.tyres}
    t = tyres[row.compound]
    n = plan[0][1] - row.lap_number
    anchor = row.lap_duration - (t.fresh_ms + row.age*t.wear_ms)/1000
    base = n*row.lap_duration + t.wear_ms*n*(n+1)/2000
    for (_, start), (name, end) in zip(plan,plan[1:]):
        base += anchor*(end-start) + stint_ms(tyres[name],end-start)/1000 + cfg.pit_s
    k = min(n,HORIZON)
    exposure = k*(k+1)/(2*HORIZON) + n-k
    expected = base + exposure*(delta + bias - t.wear_ms*HORIZON/1000)
    return base, expected


def recommend(rows, model, biases, *, structured=False):
    """Lock recommendations before reading future outcomes."""
    rows = rows.copy()
    rows["delta"] = model.predict(design(rows,"Traffic"))
    records = []
    for r in rows.itertuples():
        cfg = Settings(finish=r.finish)
        item = dict(race=r.race, driver=r.driver_number, lap=r.lap_number,
                    compound=r.compound, age=r.age, current_s=r.lap_duration,
                    prediction_s=r.lap_duration+r.delta, decision=r.decision)
        choices = []
        # plans() only reads these three fields.
        state = pd.DataFrame([dict(compound=r.compound,age=r.age,lap_number=r.lap_number)])
        for plan in plans(state,cfg):
            if r.distinct < 2 and len({t for t,_ in plan}) < 2:
                continue
            base, expected = costs(r,plan,r.delta,biases[r.compound],cfg)
            choices.append((base, expected, plan))
        item["feasible"] = len(choices)
        for idx, method in enumerate(["tyre","hybrid"]):
            plan = min(choices,key=lambda c:c[idx])[2] if choices else ()
            item[method+"_box"] = plan[0][1] if len(plan)>1 else np.nan
            item[method+"_plan"] = plan if structured else str(plan)
        records.append(item)
    return pd.DataFrame(records)


def reveal(session, locked, laps, periods):
    """Future data enters only here. An unobservable outcome is not a negative."""
    pits = timing(session, "pit")
    results = timing(session, "session_result").set_index("driver_number")
    out = locked.copy()
    actual, reasons, targets, known = [], [], [], []
    for r in out.itertuples():
        future = pits[(pits.driver_number==r.driver)&(pits.lap_number>r.lap)]
        stop = future.lap_number.min()
        actual.append(stop)
        car = laps[laps.driver_number==r.driver]
        window = car[car.lap_number.between(r.lap,r.lap+HORIZON)].sort_values("lap_number")
        complete = len(window)==HORIZON+1 and window.lap_duration.gt(0).all()
        known.append(complete or stop <= r.lap+HORIZON)
        why = "scored"
        if stop <= r.lap+HORIZON or window.lap_start.nunique()>1:
            why = "pit or set change"
        elif not complete:
            why = "incomplete"
        else:
            a,b = window.start.iloc[0],window.end.iloc[-1]
            if window.status.ne("CLEAR").any() or ((periods.start<b)&(periods.end>a)).any():
                why = "interruption"
        reasons.append(why)
        targets.append(window.lap_duration.iloc[-1] if why=="scored" else np.nan)
    out["actual_box"] = actual
    out["target_s"] = targets
    out["pace_status"] = reasons
    out["repeat_error"] = (out.current_s-out.target_s).abs()
    out["model_error"] = (out.prediction_s-out.target_s).abs()
    out["decision_scored"] = out.feasible.gt(0) & np.array(known)
    out["actual_soon"] = out.actual_box <= out.lap+HORIZON
    for method in ("tyre","hybrid"):
        out[method+"_soon"] = out[method+"_box"] <= out.lap+HORIZON
    out["offset"] = out.hybrid_box-out.actual_box
    out["completed_laps"] = out.driver.map(results.number_of_laps)
    return out


def summarize(rows):
    d = rows[rows.decision_scored]
    both = d.offset.dropna()
    return dict(checkpoints=len(rows), pace_n=rows.model_error.count(),
                repeat_mae=rows.repeat_error.mean(), model_mae=rows.model_error.mean(),
                decisions=len(d), actual_soon=d.actual_soon.sum(), predicted_soon=d.hybrid_soon.sum(),
                hits=(d.actual_soon & d.hybrid_soon).sum(),
                stay_accuracy=(~d.actual_soon).mean(),
                tyre_accuracy=(d.tyre_soon==d.actual_soon).mean(),
                hybrid_accuracy=(d.hybrid_soon==d.actual_soon).mean(),
                both_box=len(both), within_two=(both.abs()<=2).sum(), timing_mae=both.abs().mean())


def plot_results(report):
    import matplotlib.pyplot as plt
    fig, (ax, matrix) = plt.subplots(1, 2, figsize=(10,4.2), layout="constrained")
    data = report.loc[["Hungary","Monza"],["repeat_mae","model_mae"]]
    data.rename(columns={"repeat_mae":"Repeat lap", "model_mae":"XGBoost"}).plot.bar(
        ax=ax, rot=0, color=["#99aebb","#08786b"], width=.65)
    for bars in ax.containers:
        ax.bar_label(bars,fmt="%.3f",padding=3)
    ax.set_ylim(0,1.08)
    ax.set_ylabel("Mean absolute error (seconds)")
    ax.set_title("Five-lap pace   /   Lower is better",loc="left",weight="bold")
    ax.legend(ncol=2,frameon=False,loc="upper center")
    ax.spines[["top","right"]].set_visible(False)
    d = report.loc["New races"]
    tp, fp, fn = d.hits, d.predicted_soon-d.hits, d.actual_soon-d.hits
    tn = d.decisions-tp-fp-fn
    matrix.imshow([[1,0],[0,1]],cmap="BrBG",vmin=-.5,vmax=1.5,alpha=.38)
    for (i,j), value in np.ndenumerate([[tp,fp],[fn,tn]]):
        matrix.text(j,i,str(int(value)),ha="center",va="center",fontsize=20,weight="bold")
    matrix.set_xticks([0,1],["Pitted","Stayed out"])
    matrix.set_yticks([0,1],["Box","Stay out"])
    matrix.set_xlabel("Recorded action")
    matrix.set_ylabel("PitWall recommendation")
    matrix.set_title("Next five laps   /   Both races",weight="bold")
    fig.savefig(REPORTS/"charts"/"backtest.png",dpi=140)
    return fig



def run():
    typical, biases, model = inputs()
    blocks = []
    for session in RACES:
        rows,laps,periods = observations(session,typical)
        locked = recommend(rows,model,biases)
        blocks.append(reveal(session,locked,laps,periods))
    all_rows = pd.concat(blocks,ignore_index=True)
    report = {name:summarize(g) for name,g in all_rows.groupby("race",sort=False)}
    fresh = all_rows[all_rows.race!="Austria"]
    report["New races"] = summarize(fresh)
    report = pd.DataFrame(report).T
    print(report.round(4).to_string())
    print(pd.crosstab(fresh.race,fresh.pace_status))
    print(fresh.feasible.eq(0).sum())
    all_rows.to_csv(DATA/"backtest_decisions.csv",index=False)
    report.to_csv(DATA/"backtest_summary.csv")
    drivers = {key:summarize(g) for key,g in all_rows.groupby(["race","driver"])}
    pd.DataFrame(drivers).T.rename_axis(["race","driver"]).to_csv(DATA/"backtest_drivers.csv")
    plot_results(report)
    return all_rows,report


if __name__=="__main__":
    run()


