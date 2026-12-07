import numpy as np
from math import atan2, sqrt, cos, sin, atan, pi
import matplotlib.pyplot as plt
import os

RAD2DEG = 180.0 / pi

def save_azimuth_summary(event, event_number, output_folder):

    az_folder = os.path.join(output_folder, "azimuth")
    os.makedirs(az_folder, exist_ok=True)

    fig, axes = plt.subplots(1, 2, figsize=(14, 6), sharey=True)


    if "H" in event["azimuth_result"]:

        result = event["azimuth_result"]["H"]

        window = result["window"]
        azimuth = result["azimuth"]

        axes[0].scatter(
            window,
            azimuth,
            s=25
        )

        axes[0].set_title("H band")
        axes[0].set_xlabel("Window length (s)")
        axes[0].set_ylabel("Azimuth (°)")
        axes[0].set_xlim(1, 100)
        axes[0].set_ylim(0, 360)
        axes[0].grid(True)


    if "B" in event["azimuth_result"]:

        result = event["azimuth_result"]["B"]

        window = result["window"]
        azimuth = result["azimuth"]

        axes[1].scatter(
            window,
            azimuth,
            s=25
        )

        axes[1].set_title("B band")
        axes[1].set_xlabel("Window length (s)")
        axes[1].set_xlim(1, 100)
        axes[1].set_ylim(0, 360)
        axes[1].grid(True)

    fig.suptitle(
        f"Event {event_number:03d} — Azimuth Stability"
    )

    plt.tight_layout(
        rect=[0, 0.03, 1, 0.95]
    )

    outfile = os.path.join(
        az_folder,
        f"event_{event_number:03d}_azimuth_stability.png"
    )

    plt.savefig(
        outfile,
        dpi=300,
        bbox_inches="tight"
    )

    plt.close(fig)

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

def estimate_azimuth_cstyle(N, E, Z, from_idx, to_idx):

    # Extract the snippet
    N_evt = N[from_idx:to_idx]
    E_evt = E[from_idx:to_idx]
    Z_evt = Z[from_idx:to_idx]

    n = len(Z_evt)

    if n < 2:
        return np.nan, np.nan

    # Covariance sums
    YeYz = np.sum(E_evt * Z_evt)
    YnYz = np.sum(N_evt * Z_evt)
    YnYe = np.sum(N_evt * E_evt)

    YzYz = np.sum(Z_evt * Z_evt)
    YeYe = np.sum(E_evt * E_evt)
    YnYn = np.sum(N_evt * N_evt)

    # Averages (same as the original C code)
    YeYz_avg = YeYz / n
    YnYz_avg = YnYz / n
    YnYe_avg = YnYe / n
    YzYz_avg = YzYz / n


    Az = atan2(-YeYz_avg, -YnYz_avg)
    Az_deg = RAD2DEG * Az

    if Az_deg < 0:
        Az_deg += 360.0


    denom = sqrt(YnYz_avg**2 + YeYz_avg**2) + 1e-12
    R = YzYz_avg / denom

    A_coeff = -R * cos(Az)
    B_coeff = -R * sin(Az)

    residual = (
        Z_evt
        - A_coeff * N_evt
        - B_coeff * E_evt
    )

    NxN_avg = np.mean(residual**2)

    C = 1.0 - (NxN_avg / (YzYz_avg + 1e-12))

    if C < 0:
        C = 0.0
    elif C > 1:
        C = 1.0

    return Az_deg, C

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
        event.setdefault("azimuth_result", {})
        Bazi = Hazi = 0.0
        BaziSeconds = HaziSeconds = 0.0

        for band in ("L", "B", "H"):

            P = event.get("P")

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

            azimuths = []
            coherences = []

            for tw in np.arange(1.0, 101.0, 1.0):
                from_idx = np.searchsorted(time_arr, P)
                to_idx = np.searchsorted(time_arr, P + tw)

                az, coh = estimate_azimuth_cstyle(
                    Nsig, Esig, Zsig,
                    from_idx, to_idx
                )

                azimuths.append(az)
                coherences.append(coh)

            event["azimuth_result"][band] = {
                "time": time_arr,  # ADD THIS
                "window": np.arange(1.0, 101.0, 1.0),
                "azimuth": np.array(azimuths),
                "coherence": np.array(coherences),
                "incidence": np.full(len(azimuths), np.nan)
            }

        if output_folder is not None:
            save_azimuth_summary(event, ievt, output_folder)

    return true_events, diagnostics


