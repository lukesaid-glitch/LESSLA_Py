import numpy as np
from math import atan2, sqrt, cos, sin, atan, pi
import os


RAD2DEG = 180.0 / pi


def save_array_safe(array, filepath):
    if os.path.exists(filepath):
        os.remove(filepath)
    np.save(filepath, array)


def get_band_components(arrays):
    bands = {}
    for key in arrays.keys():
        parts = key.split("_")
        if len(parts) != 3:
            continue
        _, comp, band = parts
        if comp not in ("N", "E", "Z") or band not in ("L", "B", "H"):
            continue
        bands.setdefault(band, {})[comp] = key
    return {band: comps for band, comps in bands.items() if all(c in comps for c in ("N", "E", "Z"))}


def unwrap_angle(angle, reference):
    if np.isnan(angle) or np.isnan(reference):
        return angle

    if angle > reference and (angle - reference) > 180:
        angle -= 360
    elif angle < reference and (reference - angle) > 180:
        angle += 360
    return angle

def mean_angle_at_pick(series, pick_time, time_arr,
                       window_sec, range_deg=20.0):

    if pick_time is None:
        return np.nan, 0.0

    pick_time = pick_time

    idx0 = np.searchsorted(time_arr, pick_time)
    if idx0 <= 0 or idx0 >= len(series):
        return np.nan, 0.0

    half_win = window_sec / 2
    t0 = time_arr[idx0]

    mask = (time_arr >= t0 - half_win) & (time_arr <= t0 + half_win)
    vals = series[mask]

    if np.all(np.isnan(vals)):
        return np.nan, 0.0

    ref = series[idx0]
    good = [
        unwrap_angle(v, ref)
        for v in vals
        if not np.isnan(v) and abs(unwrap_angle(v, ref) - ref) <= range_deg
    ]

    if len(good) == 0:
        good = [ref]

    mean_val = np.mean(good) % 360
    seconds = len(good) * (time_arr[1] - time_arr[0])

    return mean_val, seconds


def get_azimuth_window(band):
    if band == "L":
        return 60.0
    elif band == "B":
        return 3.0
    else:  # H
        return 0.75

import matplotlib.pyplot as plt

def plot_event_azimuth_summary(event, evt_index, output_folder):


    bands = ["L", "B", "H"]
    az_res = event.get("azimuth_result", {})

    if not az_res or "Z_H_time" not in event:
        return

    P = event.get("P")
    S = event.get("S")
    start = event.get("start")
    end = event.get("end")

    fig, axs = plt.subplots(12, 1, figsize=(12, 18), sharex=True)
    fig.suptitle(
        f"Event {evt_index} | Z(L/B/H) + Azimuth diagnostics",
        fontsize=13
    )

    for i, band in enumerate(("L", "B", "H")):
        t = event.get(f"Z_{band}_time")
        z = event.get(f"Z_{band}_signal")

        if t is None or z is None:
            axs[i].text(0.5, 0.5, f"No Z({band})", ha="center", va="center")
            continue

        mask = (t >= start) & (t <= end)
        axs[i].plot(t[mask], z[mask], lw=0.8)
        axs[i].set_ylabel(f"Z({band})")
        axs[i].grid(True, alpha=0.3)


    def plot_band(ax, band, quantity, ylabel, ylim=None):
        res = az_res.get(band)
        if res is None:
            ax.text(0.5, 0.5, f"No {band}", ha="center", va="center")
            return

        t = res["time"]
        data = res[quantity]

        mask = (t >= start) & (t <= end)
        ax.plot(t[mask], data[mask], lw=1)
        ax.set_ylabel(f"{ylabel} {band}")
        if ylim:
            ax.set_ylim(*ylim)
        ax.grid(True, alpha=0.3)


    plot_band(axs[3], "L", "azimuth", "Az (°)", (0, 360))
    plot_band(axs[4], "B", "azimuth", "Az (°)", (0, 360))
    plot_band(axs[5], "H", "azimuth", "Az (°)", (0, 360))

    plot_band(axs[6], "L", "coherence", "Coh", (0, 1))
    plot_band(axs[7], "B", "coherence", "Coh", (0, 1))
    plot_band(axs[8], "H", "coherence", "Coh", (0, 1))


    plot_band(axs[9], "L", "incidence", "Inc (°)")
    plot_band(axs[10], "B", "incidence", "Inc (°)")
    plot_band(axs[11], "H", "incidence", "Inc (°)")

    for ax in axs:
        if P is not None:
            ax.axvline(P, color="b", ls="--", lw=1.2)
        if S is not None:
            ax.axvline(S, color="g", ls="--", lw=1.2)

    axs[-1].set_xlabel("Time (s)")
    plt.tight_layout(rect=[0, 0, 1, 0.96])

    fname = f"azimuth_event_{evt_index:03d}.png"
    outpath = os.path.join(output_folder, fname)



def estimate_azimuth_cstyle(N, E, Z, from_idx, to_idx, delta, time_window_seconds, time_step_seconds):
    Z_evt = Z[from_idx:to_idx]
    N_evt = N[from_idx:to_idx]
    E_evt = E[from_idx:to_idx]

    n_evt = len(Z_evt)

    azimuth = np.full(n_evt, np.nan, dtype=np.float32)
    incidence = np.full(n_evt, np.nan, dtype=np.float32)
    coherence = np.full(n_evt, np.nan, dtype=np.float32)

    time_window_samples = max(1, int(time_window_seconds / delta))
    time_step_samples   = max(1, int(time_step_seconds / delta))
    half_tw = time_window_samples // 2

    start_loop = half_tw
    end_loop = n_evt - half_tw

    for t in range(start_loop, end_loop, time_step_samples):
        YeYz = YnYz = YnYe = 0.0
        YzYz = YeYe = YnYn = NxN = 0.0



        for tw in range(t - half_tw, t + half_tw + 1):
            YeYz += E_evt[tw] * Z_evt[tw]
            YnYz += N_evt[tw] * Z_evt[tw]
            YnYe += N_evt[tw] * E_evt[tw]
            YzYz += Z_evt[tw] * Z_evt[tw]
            YeYe += E_evt[tw] * E_evt[tw]
            YnYn += N_evt[tw] * N_evt[tw]

        # averages
        YeYz_avg = YeYz / time_window_samples
        YnYz_avg = YnYz / time_window_samples
        YnYe_avg = YnYe / time_window_samples
        YzYz_avg = YzYz / time_window_samples

        # azimuth
        Az = atan2(-YeYz_avg, -YnYz_avg)
        Az_deg = RAD2DEG * Az
        if Az_deg < 0:
            Az_deg += 360.0

        # incidence
        denom = sqrt(YnYz_avg ** 2 + YeYz_avg ** 2) + 1e-12  # avoid div0
        R = YzYz_avg / denom
        inc = 90.0 - RAD2DEG * atan(R)


        A_coeff = -R * cos(Az)
        B_coeff = -R * sin(Az)

        NxN = 0.0

        for tw in range(t - half_tw, t + half_tw + 1):
            NxN += (
                           Z_evt[tw]
                           - A_coeff * N_evt[tw]
                           - B_coeff * E_evt[tw]
                   ) ** 2

        NxN_avg = NxN / time_window_samples

        C = 1.0 - (NxN_avg / YzYz_avg)

        if C < 0:
            C = 0.0
        # fill azimuth/incidence/coherence
        for ts in range(t, min(t + time_step_samples, n_evt)):
            azimuth[ts] = Az_deg
            incidence[ts] = inc
            coherence[ts] = C

    return azimuth, incidence, coherence, from_idx

def calculate_p_azimuth_stability(
        N,
        E,
        Z,
        time_arr,
        P,
        fs,
        window_lengths
):

    results = {
        "window": [],
        "azimuth": [],
        "incidence": [],
        "coherence": []
    }

    if P is None or not np.isfinite(P):
        return results



    p_idx = np.searchsorted(time_arr, P)

    if p_idx < 0 or p_idx >= len(time_arr):
        print("[P-STABILITY] P is outside available data")
        return results


    for window_sec in window_lengths:


        n_samples = int(round(window_sec * fs))

        start_idx = p_idx
        end_idx = p_idx + n_samples

        if end_idx > len(N):
            print(
                f"[P-STABILITY] "
                f"Window {window_sec:.2f}s exceeds data"
            )
            break



        N_win = N[start_idx:end_idx]
        E_win = E[start_idx:end_idx]
        Z_win = Z[start_idx:end_idx]



        YeYz = np.sum(E_win * Z_win)
        YnYz = np.sum(N_win * Z_win)
        YnYe = np.sum(N_win * E_win)

        YzYz = np.sum(Z_win * Z_win)
        YeYe = np.sum(E_win * E_win)
        YnYn = np.sum(N_win * N_win)



        count = float(len(Z_win))

        YeYz_avg = YeYz / count
        YnYz_avg = YnYz / count
        YnYe_avg = YnYe / count
        YzYz_avg = YzYz / count



        Az = atan2(
            -YeYz_avg,
            -YnYz_avg
        )

        Az_deg = RAD2DEG * Az

        if Az_deg < 0:
            Az_deg += 360.0



        denom = sqrt(
            YnYz_avg**2 +
            YeYz_avg**2
        ) + 1e-12

        R = YzYz_avg / denom

        inc = 90.0 - RAD2DEG * atan(R)



        A_coeff = -R * cos(Az)
        B_coeff = -R * sin(Az)

        NxN = np.sum(
            (
                Z_win
                - A_coeff * N_win
                - B_coeff * E_win
            ) ** 2
        )

        NxN_avg = NxN / count

        C = 1.0 - (
            NxN_avg /
            (YzYz_avg + 1e-12)
        )

        C = max(0.0, C)



        results["window"].append(window_sec)
        results["azimuth"].append(Az_deg)
        results["incidence"].append(inc)
        results["coherence"].append(C)

        print(
            f"[P-STABILITY] "
            f"P -> P+{window_sec:.2f}s | "
            f"Azimuth = {Az_deg:.2f}° | "
            f"Incidence = {inc:.2f}° | "
            f"Coherence = {C:.3f}"
        )

    for key in results:
        results[key] = np.asarray(results[key])

    return results

def plot_p_azimuth_stability(
        result,
        P,
        event_index,
        band,
        output_folder
):

    if result is None:
        return

    windows = result["window"]
    azimuth = result["azimuth"]

    if len(windows) == 0:
        print("[P-STABILITY] No results to plot")
        return

    os.makedirs(output_folder, exist_ok=True)

    fig, ax = plt.subplots(figsize=(9, 5.5))

    # Scatter plot — no connecting lines
    ax.scatter(
        windows,
        azimuth,
        s=45
    )

    ax.set_xlabel(
        "Time window after P pick (s)",
        fontsize=11
    )

    ax.set_ylabel(
        "Azimuth (°)",
        fontsize=11
    )

    ax.set_title(
        f"Event {event_index:03d} — P-pick Azimuth Stability ({band} band)"
    )

    ax.set_ylim(0, 360)

    ax.set_yticks(
        np.arange(0, 361, 45)
    )

    ax.grid(
        True,
        linestyle="--",
        alpha=0.35
    )

    ax.axvline(
        0,
        linestyle="--",
        linewidth=1
    )

    # Label each scatter point
    for x, y in zip(windows, azimuth):

        if np.isfinite(y):

            ax.annotate(
                f"{y:.1f}°",
                (x, y),
                xytext=(0, 7),
                textcoords="offset points",
                ha="center",
                fontsize=8
            )

    plt.tight_layout()

    fname = (
        f"event_{event_index:03d}_"
        f"{band}_P_azimuth_stability.png"
    )

    outpath = os.path.join(
        output_folder,
        fname
    )

    plt.savefig(
        outpath,
        dpi=200,
        bbox_inches="tight"
    )

    plt.close(fig)

    print(
        f"[P-STABILITY] Saved: {outpath}"
    )

def get(evt, key):
    mapping = {"A": "start", "F": "end", "P": "start", "S": "end"}
    return evt[mapping.get(key, key)]


def process_azimuth_event(true_events, arrays, fs,
                          preEventTime=30.0,
                          postEventTime=30.0,
                          range_deg=35.0,
                          output_folder=None, event_index=None):
    delta = 1.0 / fs
    diagnostics = {}
    bands = get_band_components(arrays)

    for i, event in enumerate(true_events):
        ievt = event_index if event_index is not None else i
        ievt = ievt + 1
        diagnostics[ievt] = {}

        Bazi = Hazi = 0.0
        Binc = Hinc = 0.0
        BaziSamples = HaziSamples = 0
        BincSamples = HincSamples = 0
        BaziSeconds = HaziSeconds = 0.0

        for band in ("L", "B", "H"):


            if band not in bands:
                continue

            keys = bands[band]
            Nsig = arrays[keys["N"]]["signal"]
            Esig = arrays[keys["E"]]["signal"]
            Zsig = arrays[keys["Z"]]["signal"]
            time_arr = arrays[keys["Z"]]["time"]

            if band == "L":
                event["Z_L_time"] = time_arr
                event["Z_L_signal"] = Zsig

            elif band == "B":
                event["Z_B_time"] = time_arr
                event["Z_B_signal"] = Zsig

            elif band == "H":
                event["Z_H_time"] = time_arr
                event["Z_H_signal"] = Zsig

            if event["start"] - preEventTime < 0:
                from_time = event["start"]
            else:
                from_time = event["start"] - preEventTime

            to_time = event["end"] + postEventTime

            from_idx = np.searchsorted(time_arr, from_time)
            to_idx = np.searchsorted(time_arr, to_time)

            from_idx = max(0, from_idx)
            to_idx = min(len(time_arr), to_idx)

            az_win = get_azimuth_window(band)
            tw = az_win
            ts = az_win / 4  #2

            # print(
            #     f"[IDX] Event {ievt} Band {band} | "
            #     f"from_idx={from_idx}, to_idx={to_idx}, "
            #     f"half_tw={int((az_win / delta) // 2)}, "
            #     f"len(Z)={len(Zsig)}"
            # )

            az_evt, inc_evt, coh_evt, offset = estimate_azimuth_cstyle(
                Nsig, Esig, Zsig, from_idx, to_idx, delta, tw, ts
            )
            # print(
            #     f"[ESTIMATE] Event {ievt} Band {band} | len(az_evt)={len(az_evt)}, len(inc_evt)={len(inc_evt)}, offset={offset}")
            az = np.full(len(time_arr), np.nan, dtype=np.float32)
            inc = np.full(len(time_arr), np.nan, dtype=np.float32)
            coh = np.full(len(time_arr), np.nan, dtype=np.float32)

            az[offset:offset + len(az_evt)] = az_evt
            inc[offset:offset + len(inc_evt)] = inc_evt
            coh[offset:offset + len(coh_evt)] = coh_evt



            valid_az = np.isfinite(az)
            valid_inc = np.isfinite(inc)
            valid_coh = np.isfinite(coh)

            print(
                f"[CHECK] Event {ievt} Band {band} | "
                f"az valid: {np.sum(valid_az)} / {len(az)}, "
                f"inc valid: {np.sum(valid_inc)}, "
                f"coh valid: {np.sum(valid_coh)}"
            )

            diagnostics[ievt][band] = {"az_series": az, "inc_series": inc, "coh_series": coh}

            P = event.get("P")

            if P is None:
                # print(f"[AZ-P] Event {ievt} Band {band} | No valid P pick")
                continue
            azi_mean, azi_seconds = mean_angle_at_pick(
                az,
                P,
                time_arr,
                window_sec=az_win,
                range_deg=range_deg
            )
            event.setdefault("azimuth_at_P", {})
            event["azimuth_at_P"][band] = azi_mean

            inc_mean, _ = mean_angle_at_pick(
                inc,
                P,
                time_arr,
                window_sec=az_win,
                range_deg=range_deg
            )
            event.setdefault("incidence_at_P", {})
            event["incidence_at_P"][band] = inc_mean

            event.setdefault("azimuth_P_seconds", {})
            event["azimuth_P_seconds"][band] = azi_seconds
            # print(
            #     f"[AZ-P] Event {ievt} Band {band} | "
            #     f"P={P:.3f}s | "
            #     f"Az(P)={azi_mean:.1f}° | "
            #     f"window={az_win:.2f}s"
            # )

            if band == "B":
                Bazi, BaziSeconds = azi_mean, azi_seconds
                Binc = inc_mean
            elif band == "H":
                Hazi, HaziSeconds = azi_mean, azi_seconds
                Hinc = inc_mean

            time = time_arr

            event.setdefault("azimuth_result", {})
            event["azimuth_result"][band] = {
                "time": time,
                "azimuth": az,
                "incidence": inc,
                "coherence": coh,
                "az_win": az_win,
            }


            if output_folder is not None:
                os.makedirs(output_folder, exist_ok=True)

                base_name = f"event_{ievt:03d}"

                az_path = os.path.join(output_folder, f"{base_name}_azimuth.npy")
                inc_path = os.path.join(output_folder, f"{base_name}_incidence.npy")
                coh_path = os.path.join(output_folder, f"{base_name}_coherence.npy")



                band_data = {
                    "time": time_arr,
                    "azimuth": az,
                    "incidence": inc,
                    "coherence": coh,
                    "from_idx": from_idx,
                    "to_idx": to_idx,
                    "fs": fs,
                    "az_win": az_win
                }

                np.save(
                    os.path.join(output_folder, f"{base_name}_{band}_polar.npy"),
                    band_data,
                    allow_pickle=True
                )

                # print(f"[SAVE] Event {ievt} Band {band} arrays saved")


        if event.get("is_true", True):
            if output_folder is not None:
                plot_event_azimuth_summary(event, ievt, output_folder)


        dur_norm = max((event["end"] - event["start"]) / 4.0, delta)

        if BaziSeconds > HaziSeconds and BaziSeconds > 0:
            event["azimuth"] = Bazi
            event["incidence"] = Binc
            event["AziQua"] = BaziSeconds / dur_norm
            event["azimuth_band"] = "B"

        elif HaziSeconds > BaziSeconds and HaziSeconds > 0:
            event["azimuth"] = Hazi
            event["incidence"] = Hinc
            event["AziQua"] = HaziSeconds / dur_norm
            event["azimuth_band"] = "H"

        else:
            event["azimuth"] = np.nan if (BaziSeconds + HaziSeconds) == 0 else 0.5 * (Bazi + Hazi)
            event["incidence"] = np.nan if (BaziSeconds + HaziSeconds) == 0 else 0.5 * (Binc + Hinc)
            event["AziQua"] = 0.0
            event["azimuth_band"] = "BH-avg"

    return true_events, diagnostics


