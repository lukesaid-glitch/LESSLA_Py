import os
import numpy as np
import matplotlib.pyplot as plt


def circular_mean_deg(angles_deg, weights=None):

    angles_rad = np.deg2rad(angles_deg)

    if weights is None:
        sin_sum = np.sum(np.sin(angles_rad))
        cos_sum = np.sum(np.cos(angles_rad))
    else:
        sin_sum = np.sum(weights * np.sin(angles_rad))
        cos_sum = np.sum(weights * np.cos(angles_rad))

    mean_angle = np.arctan2(sin_sum, cos_sum)
    return np.mod(np.rad2deg(mean_angle), 360.0)




def run_picks(arrays_dict, true_events, output_folder, t_start=0, t_end=86400, show_plots=True):
    print("[INFO] Running STA/LTA picker on events in memory...")

    plots_folder = os.path.join(output_folder, "plots")
    os.makedirs(plots_folder, exist_ok=True)

    def power_sta_lta(data, delta, STAsec, LTAsec, timeWindow, pickRatioVal):
        npts = len(data)
        STAwin = max(1, int(STAsec / delta))
        LTAwin = max(1, int(LTAsec / delta))
        timeWindowSamples = max(1, int(timeWindow / delta))

        sta = np.zeros(npts)
        lta = np.zeros(npts)
        stalta = np.zeros(npts)
        picks = []

        first_pulse = None
        lowSTALTA = 10.0
        lowTime = 0
        picked = False
        currentlow = 1.0
        pickTime = 0

        for t in range(npts):
            if data[t] != 0 and first_pulse is None:
                first_pulse = t
                lowTime = t

            if first_pulse is None:
                continue

            if t == first_pulse:
                sta[t] = data[t] ** 2
                lta[t] = data[t] ** 2
                continue

            if (t - first_pulse) < STAwin:
                STA = (sta[t - 1] * (t - first_pulse) + data[t] ** 2) / ((t - first_pulse) + 1)
            else:
                STA = (sta[t - 1] * STAwin + data[t] ** 2 - data[t - STAwin] ** 2) / STAwin
            sta[t] = STA

            if (t - first_pulse) < LTAwin:
                LTA = (lta[t - 1] * (t - first_pulse) + data[t] ** 2) / ((t - first_pulse) + 1)
            else:
                LTA = (lta[t - 1] * LTAwin + data[t] ** 2 - data[t - LTAwin] ** 2) / LTAwin
            lta[t] = LTA

            if LTA < 1e-10:
                continue

            stalta[t] = STA / LTA

            hw = min(2, timeWindowSamples // 2)
            stalta[t] = np.mean(stalta[max(0, t - hw):t + hw + 1])

            if lowSTALTA == 10.0:
                lowSTALTA = stalta[t]

            if t > 0 and stalta[t] < stalta[t - 1]:
                lowSTALTA = stalta[t]
                lowTime = t

            if (not picked) and ((stalta[t] - lowSTALTA) > 1) and ((stalta[t] / lowSTALTA) > pickRatioVal):
                pickTime = lowTime
                picked = True
                currentlow = max(lowSTALTA, 1.0)

            elif picked and ((stalta[t] - lowSTALTA) > 1) and ((stalta[t] / lowSTALTA) > pickRatioVal) and (
                    currentlow != lowSTALTA):
                pickMaxValue = np.max(np.abs(data[pickTime:t + 1]))
                PVratio = np.max(stalta[pickTime:t + 1] / currentlow)
                picks.append({
                    "time": pickTime * delta,
                    "max_amp": pickMaxValue,
                    "PVratio": PVratio
                })
                picked = False
                currentlow = lowSTALTA

        if picked:
            pickMaxValue = np.max(np.abs(data[pickTime:]))
            PVratio = np.max(stalta[pickTime:] / currentlow)
            picks.append({
                "time": pickTime * delta,
                "max_amp": pickMaxValue,
                "PVratio": PVratio
            })

        return sta, lta, stalta, picks, np.max(stalta)


    all_event_picks = {}
    C = 0
    for ev in true_events:
        event_type = ev.get("preliminary_type", "")
        max_amp = ev.get("max_amp", 0)
        channels = ev.get("channels", [])
        event_id = f"{event_type}_{ev['start']:.2f}_{ev['end']:.2f}"
        all_event_picks[event_id] = []
        event_channel_data = {}

        print(f"\n[INFO] Processing event {event_type}: {ev['start']:.2f}s–{ev['end']:.2f}s")

        all_channels = list(arrays_dict.keys())

        for ch in all_channels:
            if ch in arrays_dict:
                data_entry = arrays_dict[ch]
            else:
                matches = [k for k in arrays_dict.keys() if k.endswith(f"_{ch}")]
                if matches:
                    data_entry = arrays_dict[matches[0]]
                else:
                    print(f"   [WARN] Channel {ch} not in arrays_dict")
                    continue

            signal = data_entry["signal"]
            time = data_entry["time"]
            mask = (time >= ev["start"]) & (time <= ev["end"])
            if not np.any(mask):
                continue

            data = signal[mask]
            time_seg = time[mask]
            delta = np.mean(np.diff(time_seg))
            ftype = ch.split('_')[-1]

            # Parameter selection
            if event_type == "T":
                if ftype == "L":
                    pickRatioValue = max(np.log10(max_amp) / 1.5, 2)
                    STAwin, LTAwin = 10, 500
                elif ftype == "B":
                    pickRatioValue = np.log10(max_amp) / 3.0
                    STAwin, LTAwin = 4, 100
                elif ftype == "H":
                    pickRatioValue = np.log10(max_amp) / 3.0
                    STAwin, LTAwin = 3, 100
                else:
                    continue

            if event_type == "R":
                if ftype == "L":
                    pickRatioValue = max(np.log10(max_amp) / 1.5, 2)
                    STAwin, LTAwin = 10, 500
                elif ftype == "B":
                    pickRatioValue = np.log10(max_amp) / 3.0
                    STAwin, LTAwin = 4, 100
                elif ftype == "H":
                    pickRatioValue = np.log10(max_amp) / 3.0
                    STAwin, LTAwin = 3, 100
                else:
                    continue


            elif event_type == "L":
                if ftype == "L":
                    pickRatioValue = np.log10(max_amp) / 1.5
                    STAwin, LTAwin = 10, 50
                elif ftype == "B":
                    pickRatioValue = np.log10(max_amp) / 3.0
                    STAwin, LTAwin = 2.5, 20
                elif ftype == "H":
                    pickRatioValue = np.log10(max_amp) / 3.0
                    STAwin, LTAwin = 2.5, 20
                else:
                    continue


            elif event_type == "N":
                if ftype == "B":
                    pickRatioValue = np.log10(max_amp) / 4.0
                    STAwin, LTAwin = 0.5, 4
                elif ftype == "H":
                    pickRatioValue = np.log10(max_amp) / 4.5
                    STAwin, LTAwin = 0.5, 4.0
                else:
                    continue

            if event_type == "R":
                if ftype == "L":
                    timeWindow = 1.0
                elif ftype == "B":
                    timeWindow = 0.5
                elif ftype == "H":
                    timeWindow = 0.1

            elif event_type == "T":
                if ftype == "L":
                    timeWindow = 1.0
                elif ftype == "B":
                    timeWindow = 0.5
                elif ftype == "H":
                    timeWindow = 0.1

            elif event_type == "L":
                if ftype == "L":
                    timeWindow = 1.0
                elif ftype == "B":
                    timeWindow = 0.05
                elif ftype == "H":
                    timeWindow = 0.1

            elif event_type == "N":
                if ftype == "B":
                    timeWindow = 0.05
                elif ftype == "H":
                    timeWindow = 0.0125

            if event_type == "R":
                TimeWindow = 2.5
            elif event_type == "T":
                TimeWindow = 2.5
            elif event_type == "L":
                TimeWindow = 1.0
            elif event_type == "N":
                TimeWindow = 0.25

            print(
                f"   {ch}: max_amp={max_amp:.3f}, pickRatioValue={pickRatioValue:.3f}, TimeWindow={timeWindow:.2f}, STAwin={STAwin}, LTAwin={LTAwin}")

            sta, lta, cft, picks_list, max_stalta = power_sta_lta(
                data, delta, STAwin, LTAwin, timeWindow, pickRatioValue
            )

            print(f"   {ch}: found {len(picks_list)} picks (from C-like logic)")

            picks_ch = []
            for pk in picks_list:
                onset_time = pk["time"]
                idx = int(round(onset_time / delta))
                idx = max(0, min(idx, len(time_seg) - 1))
                picks_ch.append({
                    "channel": ch,
                    "onset_time": float(time_seg[idx]),
                    "offset_time": float(time_seg[idx]),
                    "pv_ratio": pk.get("PVratio", 0.0),
                    "component": ftype
                })

            all_event_picks[event_id].extend(picks_ch)

            event_channel_data[ch] = {
                "time_seg": time_seg,
                "data": data,
                "sta": sta,
                "lta": lta,
                "cft": cft,
                "picks": picks_list,
                "pickRatioValue": pickRatioValue
            }

        event_picks = sorted(all_event_picks[event_id], key=lambda p: p["onset_time"])
        clusters = []

        for pick in event_picks:
            t = pick["onset_time"]
            amp = max_amp
            pv_ratio = pick["pv_ratio"]
            comp = pick["component"]
            if "L" in comp:
                grade = 1.0
            elif "B" in comp:
                grade = 3.0
            elif "H" in comp:
                grade = 5.0
            else:
                grade = 0.0

            if clusters and t - clusters[-1]["UpperTime"] <= (TimeWindow / 2):
                c = clusters[-1]
                c["count"] += 1
                c["UpperTime"] = t + (TimeWindow / c["count"])
                c["gradient"] = max(c["gradient"], pv_ratio)
                c["max"] = max(c["max"], amp)
                c["grade"] += grade
                c["clusterPick"] = ((c["clusterPick"] * (c["count"] - 1)) + t) / c["count"]
            else:
                clusters.append({
                    "clusterID": len(clusters) + 1,
                    "count": 1,
                    "gradient": pv_ratio,
                    "grade": grade,
                    "max": amp,
                    "LowwerTime": t,
                    "UpperTime": t + (TimeWindow / 2),
                    "clusterPick": t,
                })

        clusters = [c for c in clusters if c["clusterPick"] <= ev["end"]]
        clusters.sort(key=lambda c: (c["grade"], c["gradient"]), reverse=True)
        if len(clusters) >= 2:
            pick1, pick2 = sorted([clusters[0]["clusterPick"], clusters[1]["clusterPick"]])
            ev["P_pick"], ev["S_pick"] = pick1, pick2
            ev["synthetic_S"] = False
        elif len(clusters) == 1:
            ev["P_pick"] = clusters[0]["clusterPick"]
            ev["S_pick"] = ev["P_pick"] + 0.01  # placeholder
            ev["synthetic_S"] = True
        else:
            ev["P_pick"] = ev["S_pick"] = None

        ev["P"] = ev["P_pick"]
        ev["S"] = ev["S_pick"]



        if ev.get("P_pick") and "azimuth_result" in ev:

            ev["azimuth_band"] = None
            ev["azimuth_P"] = None
            ev["incidence_P"] = None
            ev["coherence_P"] = None
            ev["azimuth_time"] = None

        if ev.get("P_pick") and ev.get("S_pick"):

            sp_diff = ev["S_pick"] - ev["P_pick"]
            ev["SP_diff"] = sp_diff

            if sp_diff <= 4:
                ev["refined_type"] = "N"  # Near (quarry / surface)
            elif 4 < sp_diff <= 15:
                ev["refined_type"] = "L"  # Local
            elif 15 < sp_diff <= 120:
                ev["refined_type"] = "R"  # Regional
            else:
                ev["refined_type"] = "T"  # Teleseismic

            if ev["refined_type"] == "N":
                # Very near events (quarry blasts)
                ev["distance_km"] = 2.5 * sp_diff

            elif ev["refined_type"] in ("L", "R"):
                # Local & regional polynomial fit
                ev["distance_km"] = 0.0426 * (sp_diff ** 2) + 7.5882 * sp_diff

            else:  # Teleseismic
                ev["distance_km"] = None

            # --- P travel time & origin time (Section 5.10) ---
            ev["P_travel_time"] = 1.3482 * sp_diff
            ev["origin_time"] = ev["P_pick"] - ev["P_travel_time"]

        else:
            ev["SP_diff"] = None
            ev["refined_type"] = "Unclassified"
            ev["distance_km"] = None
            ev["P_travel_time"] = None
            ev["origin_time"] = None

        print(f"[INFO] Event {event_type}: S–P = {ev['SP_diff']}, Refined type = {ev['refined_type']}, Distance = {ev['distance_km']}, Origin time = {ev['origin_time']}")

        if show_plots and event_channel_data:
            n_ch = len(event_channel_data)
            fig, axs = plt.subplots(n_ch, 1, figsize=(12, 2.2 * n_ch), sharex=True)
            if n_ch == 1:
                axs = [axs]

            fig.suptitle(f"Event {C} | Type {event_type}", fontsize=13)

            for ax, (ch, ch_data) in zip(axs, event_channel_data.items()):
                ts = ch_data["time_seg"]
                d = ch_data["data"]
                ax.plot(ts, d, lw=0.8, color="k")
                ax.set_ylabel(ch, rotation=0, labelpad=30, fontsize=9)



                if ev.get("P_pick"):
                    ax.axvline(ev["P_pick"], color="b", ls="--", lw=1.2)
                if ev.get("S_pick"):
                    ax.axvline(ev["S_pick"], color="g", ls="--", lw=1.2)

                ax.grid(True, alpha=0.25)

            axs[-1].set_xlabel("Time (s)")
            plt.tight_layout(rect=[0, 0, 1, 0.96])

            fname = f"Event_{C}_waveforms.png"
            outpath = os.path.join(output_folder, fname)
            plt.savefig(outpath, dpi=200, bbox_inches="tight")
            print(f"[PLOT] Saved {outpath}")
            plt.close(fig)

            for ch, ch_data in event_channel_data.items():
                ts = ch_data["time_seg"]
                sta = ch_data["sta"]
                lta = ch_data["lta"]
                cft = ch_data["cft"]

                fig, ax = plt.subplots(3, 1, figsize=(10, 6), sharex=True)

                ax[0].plot(ts, sta)
                ax[0].set_ylabel("STA")

                ax[1].plot(ts, lta)
                ax[1].set_ylabel("LTA")

                ax[2].plot(ts, cft)
                ax[2].set_ylabel("STA/LTA")
                ax[2].set_xlabel("Time (s)")

                if ev.get("P_pick"):
                    for a in ax:
                        a.axvline(ev["P_pick"], color="b", ls="--")

                if ev.get("S_pick"):
                    for a in ax:
                        a.axvline(ev["S_pick"], color="g", ls="--")

                plt.tight_layout()

                fname = f"Event_{C}_{ch}_STALTA.png"
                outpath = os.path.join(plots_folder, fname)

                plt.savefig(outpath, dpi=200, bbox_inches="tight")
                plt.close(fig)

                print(f"[PLOT] Saved STA/LTA: {outpath}")

            C += 1
    return all_event_picks






