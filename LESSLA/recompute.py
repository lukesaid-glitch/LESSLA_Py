import os
import numpy as np
import csv
from ml import get_amplitude, getMl
from obspy import read_inventory
from azimuth_estimation_recompute import (
    mean_angle_at_pick,
    process_azimuth_event,
    get_band_components,
    calculate_p_azimuth_stability,
    plot_p_azimuth_stability
)
import matplotlib.pyplot as plt
from pathlib import Path

STATIONS = {
    "WDD":  {"lat": 35.8373,   "lon": 14.5242,   "elev": 44.0},
    "MSDA": {"lat": 35.901233, "lon": 14.483952, "elev": 81.0},
    "XLND": {"lat": 36.032335, "lon": 14.22011,  "elev": 24.0},

    "CBH9": {"lat": 36.0140,   "lon": 14.3314,   "elev": None},
    "HQIM": {"lat": 35.8276,   "lon": 14.4427,   "elev": None},
    "MELT": {"lat": 35.9747,   "lon": 14.3427,   "elev": None},
    "QALA": {"lat": 36.0356,   "lon": 14.3114,   "elev": None},
    "UMGC": {"lat": 36.0341,   "lon": 14.2649,   "elev": None},
    "XROB": {"lat": 35.8432,   "lon": 14.5675,   "elev": None},
}



BASE_DIR = Path(__file__).resolve().parent

download_folder = BASE_DIR / "newdata"
data_folder = BASE_DIR / "data"
base_output_folder  = BASE_DIR / "output_1"



def recompute_azimuth_from_saved(event, event_index, azimuth_folder):

    Bazi = Hazi = 0.0
    Binc = Hinc = 0.0

    BaziSeconds = HaziSeconds = 0.0

    for band in ("B", "H"):

        polar_file = os.path.join(
            azimuth_folder,
            f"event_{event_index+1:03d}_{band}_polar.npy"
        )

        if not os.path.exists(polar_file):
            print(f"[WARN] Missing {polar_file}")
            continue

        data = np.load(
            polar_file,
            allow_pickle=True
        ).item()

        az = data["azimuth"]
        inc = data["incidence"]
        time_arr = data["time"]
        az_win = data["az_win"]

        azi_mean, azi_seconds = mean_angle_at_pick(
            az,
            event["P"],
            time_arr,
            window_sec=az_win,
            range_deg=20.0
        )

        inc_mean, _ = mean_angle_at_pick(
            inc,
            event["P"],
            time_arr,
            window_sec=az_win,
            range_deg=20.0
        )

        if band == "B":
            Bazi = azi_mean
            Binc = inc_mean
            BaziSeconds = azi_seconds

        elif band == "H":
            Hazi = azi_mean
            Hinc = inc_mean
            HaziSeconds = azi_seconds

    dur_norm = max(
        (event["end"] - event["start"]) / 4.0,
        0.01
    )

    if BaziSeconds > HaziSeconds and BaziSeconds > 0:
        event["azimuth"] = Bazi
        event["incidence"] = Binc
        event["AziQua"] = BaziSeconds / dur_norm

    elif HaziSeconds > BaziSeconds and HaziSeconds > 0:
        event["azimuth"] = Hazi
        event["incidence"] = Hinc
        event["AziQua"] = HaziSeconds / dur_norm

    else:
        event["azimuth"] = np.nan

    return event

def save_azimuth_data(event, event_index, output_folder):
    az_data = event.get("azimuth_result", None)

    if az_data is None:
        print("[WARN] No azimuth data to save")
        return

    save_dict = {}

    for band, data in az_data.items():
        save_dict[f"{band}_time"] = data["time"]
        save_dict[f"{band}_azimuth"] = data["azimuth"]
        save_dict[f"{band}_incidence"] = data["incidence"]
        save_dict[f"{band}_coherence"] = data["coherence"]

    fname = f"event_azimuth_{event_index:03d}.npz"
    outpath = os.path.join(output_folder, fname)

    np.savez(outpath, **save_dict)

    print(f"[INFO] Azimuth data saved: {outpath}")

def save_catalog(events, csv_file, fieldnames=None):
    if fieldnames is None:
        fieldnames = list(events[0].keys())

    def fmt(val):
        if isinstance(val, set):
            return ",".join(sorted(val))

        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return f"{val:.2f}"

        return val

    cleaned_events = []
    for ev in events:
        cleaned = {k: fmt(v) for k, v in ev.items()}
        cleaned_events.append(cleaned)

    with open(csv_file, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(cleaned_events)

    print(f"[INFO] Catalog saved: {csv_file}")

def get_map_region(latitude, longitude):
    if not np.isfinite(latitude) or not np.isfinite(longitude):
        return "undefined"
    if 35.0 <= latitude <= 36.5 and 13.5 <= longitude <= 16.0:
        return "Malta"
    if 36.5 <= latitude <= 38.5 and 12.0 <= longitude <= 16.0:
        return "Sicily"
    if 38.5 <= latitude <= 40.0 and 10.0 <= longitude <= 19.0:
        return "Italy"
    if 36.0 <= latitude <= 40.0 and 20.0 <= longitude <= 30.0:
        return "Greece"
    if 33.0 <= latitude <= 36.5 and 22.0 <= longitude <= 28.0:
        return "Crete"
    if 25.0 <= latitude <= 35.0 and 10.0 <= longitude <= 20.0:
        return "Libya"
    if 25.0 <= latitude <= 35.0 and 20.0 <= longitude <= 32.0:
        return "Egypt"
    if 34.0 <= latitude <= 37.5 and 8.0 <= longitude <= 13.0:
        return "Tunisia"
    if 35.0 <= latitude <= 38.0 and 16.0 <= longitude <= 22.0:
        return "Ionian Sea"
    return "undefined"

def locate_event(event, station_lat, station_lon):
    P = event.get("P")
    S = event.get("S")

    if P is None or S is None:
        event["distance_km"] = np.nan
        event["origin"] = np.nan
        event["t0"] = np.nan
        event["latitude"] = np.nan
        event["longitude"] = np.nan
        return event

    dt = S - P

    if dt <= 0:
        event["distance_km"] = np.nan
        event["origin"] = np.nan
        event["t0"] = np.nan
        event["latitude"] = np.nan
        event["longitude"] = np.nan
        return event


    event_type = str(event.get("Type", "")).strip().lower()

    if event_type in ("near", "blast"):
        distance_km = 2.5 * dt
        print(
            f"[LOCATION] Type={event_type} -> "
            f"distance = 2.5 * dt = {distance_km:.2f} km"
        )

    else:
        distance_km = (
                0.0426 * dt * dt
                + 7.5882 * dt
        )
        print(
            f"[LOCATION] Type={event_type or 'regional'} -> "
            f"regional distance equation = {distance_km:.2f} km"
        )

    event["distance_km"] = distance_km

    event["distance_km"] = distance_km
    event["origin"] = P - 1.3482 * dt
    event["t0"] = event["origin"]


    az = event.get("azimuth")

    if az is None or not np.isfinite(az):
        event["latitude"] = np.nan
        event["longitude"] = np.nan
        event["region"] = "undefined"
        return event

    R = 6371.0
    b = distance_km / R

    lat1 = np.deg2rad(station_lat)
    lon1 = np.deg2rad(station_lon)
    azr = np.deg2rad(az)

    lat2 = np.arcsin(
        np.sin(lat1) * np.cos(b)
        + np.cos(lat1) * np.sin(b) * np.cos(azr)
    )

    lon2 = lon1 + np.arctan2(
        np.sin(azr) * np.sin(b) * np.cos(lat1),
        np.cos(b) - np.sin(lat1) * np.sin(lat2)
    )

    event["latitude"] = np.rad2deg(lat2)
    event["longitude"] = np.rad2deg(lon2)
    event["region"] = get_map_region(
        event["latitude"],
        event["longitude"]
    )

    return event
def getMd(event):
    P = event.get("P")
    F = event.get("F")
    if P is None or F is None:
        return np.nan
    duration = F - P
    if duration <= 0:
        return np.nan
    return 2.58 * np.log10(duration) - 1.86



import matplotlib.pyplot as plt
import geopandas as gpd
WORLD = gpd.read_file("https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_coastline.zip")

def plot_event_map(event, station_lat, station_lon,
                   evt_index=None, output_folder=None):

    dist_km = event.get("distance_km")
    az = event.get("azimuth")

    try:
        dist_km = float(dist_km)
        az = float(az)

    except (TypeError, ValueError):
        print("[MAP] Skipping event (invalid numeric values)")
        return

    if not np.isfinite(dist_km) or not np.isfinite(az):
        print("[MAP] Skipping event (non-finite values)")
        return

    km_per_deg_lat = 111.32
    km_per_deg_lon = (
            111.32 * np.cos(np.deg2rad(station_lat))
    )

    r_lat = dist_km / km_per_deg_lat
    r_lon = dist_km / km_per_deg_lon

    theta = np.linspace(0, 2 * np.pi, 360)

    circle_lat = (
            station_lat +
            r_lat * np.sin(theta)
    )

    circle_lon = (
            station_lon +
            r_lon * np.cos(theta)
    )

    az_rad = np.deg2rad(az)

    evt_lat = (
            station_lat +
            r_lat * np.cos(az_rad)
    )

    evt_lon = (
            station_lon +
            r_lon * np.sin(az_rad)
    )

    # -----------------------------
    # Create map
    # -----------------------------

    fig, ax = plt.subplots(figsize=(7, 7))

    margin = max(r_lat, r_lon) * 1.8

    xmin = station_lon - margin
    xmax = station_lon + margin
    ymin = station_lat - margin
    ymax = station_lat + margin

    # Plot countries/coastlines
    WORLD.plot(
        ax=ax,
        facecolor="0.9",
        edgecolor="black",
        linewidth=0.5
    )

    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)


    ax.plot(
        circle_lon,
        circle_lat,
        "k--",
        linewidth=1,
        label="S-P distance"
    )


    ax.plot(
        [station_lon, evt_lon],
        [station_lat, evt_lat],
        "r-",
        linewidth=2,
        label="Azimuth"
    )


    ax.scatter(
        station_lon,
        station_lat,
        c="blue",
        s=80,
        marker="^",
        zorder=5,
        label="Station"
    )



    ax.scatter(
        evt_lon,
        evt_lat,
        c="red",
        s=50,
        zorder=6,
        label="Epicentre"
    )

    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")

    ax.grid(
        linestyle="--",
        linewidth=0.5,
        alpha=0.5
    )

    ax.legend()

    if output_folder is not None:

        if evt_index is None:
            fname = "event_map.png"

        else:
            fname = f"event_map_{evt_index:03d}.png"

        outpath = os.path.join(
            output_folder,
            fname
        )

        plt.savefig(
            outpath,
            dpi=200,
            bbox_inches="tight"
        )

        print(f"[MAP] Saved {outpath}")

    plt.close(fig)


def safe_float(x):
    try:
        if x is None or x == "":
            return np.nan
        return float(x)
    except:
        return np.nan


def save_csv(self):

    os.makedirs(os.path.dirname(self.csv_file), exist_ok=True)

    with open(self.csv_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(self.headers)
        writer.writerows(self.rows)


def recompute_event(run_date, station_name, event_index, P, S):


    data_output_folder = os.path.join(base_output_folder, f"{run_date}_{station_name}", "data")
    plot_output_folder = os.path.join(base_output_folder, f"{run_date}_{station_name}", "plots")
    report_output_folder = os.path.join(base_output_folder, f"{run_date}_{station_name}", "reports")
    azimuth_output_folder = os.path.join(base_output_folder, f"{run_date}_{station_name}", "azimuth")

    STATIONS = {
        "WDD": {"lat": 35.8373, "lon": 14.5242, "elev": 44.0},
        "MSDA": {"lat": 35.901233, "lon": 14.483952, "elev": 81.0},
        "XLND": {"lat": 36.032335, "lon": 14.22011, "elev": 24.0},

        "CBH9": {"lat": 36.0140, "lon": 14.3314, "elev": None},
        "HQIM": {"lat": 35.8276, "lon": 14.4427, "elev": None},
        "MELT": {"lat": 35.9747, "lon": 14.3427, "elev": None},
        "QALA": {"lat": 36.0356, "lon": 14.3114, "elev": None},
        "UMGC": {"lat": 36.0341, "lon": 14.2649, "elev": None},
        "XROB": {"lat": 35.8432, "lon": 14.5675, "elev": None},
    }

    station = STATIONS[station_name]
    currentLatitude = station["lat"]
    currentLongitude = station["lon"]

    response_folder = BASE_DIR / "instrument response"

    inventory = read_inventory(
        response_folder / f"{station_name}_response.xml"
    )

    print(
        f"[INFO] Loaded inventory: "
        f"{station_name}_response.xml"
    )

    arrays = {}

    for fname in os.listdir(data_output_folder):
        if fname.endswith(".npy"):
            key = fname.replace(".npy", "")
            arrays[key] = np.load(os.path.join(data_output_folder, fname), allow_pickle=True).item()

    print(f"[INFO] Loaded {len(arrays)} arrays")

    csv_file = os.path.join(report_output_folder, f"true_event_catalog_{station_name}_{run_date}.csv")

    true_events = []

    with open(csv_file, newline='') as f:
        reader = csv.DictReader(f)
        original_fieldnames = reader.fieldnames
        for row in reader:

            row = dict(row)
            row["start"] = safe_float(row.get("start"))
            row["p"] = safe_float(row.get("p"))
            row["s"] = safe_float(row.get("s"))
            row["end"] = safe_float(row.get("f"))
            row["duration"] = safe_float(row.get("duration"))

            row["azimuth"] = safe_float(row.get("azimuth"))
            row["distance_km"] = safe_float(row.get("distance_km"))
            row["latitude"] = safe_float(row.get("latitude"))
            row["longitude"] = safe_float(row.get("longitude"))

            row["origin"] = safe_float(row.get("origin"))
            row["t0"] = safe_float(row.get("t0"))
            row["horizontal_max_amp"] = safe_float(row.get("horizontal_max_amp"))
            row["snr"] = safe_float(row.get("snr"))
            row["md"] = safe_float(row.get("md"))
            row["ml"] = safe_float(row.get("ml"))

            for s in [
                "region",
                "channels",
                "classification",
                "Approval",
                "Quality",
                "Comment",
                "Type",
                "azimuth_pick"
            ]:
                row[s] = row.get(s, "A")

            true_events.append(row)

    print(f"[INFO] Loaded {len(true_events)} events")

    # ================= SELECT EVENT =================
    if event_index < 0 or event_index >= len(true_events):
        print("[ERROR] Invalid event index")
        return

    event = true_events[event_index]

    event["P"] = float(P)
    event["S"] = float(S)


    print("")
    print("=" * 70)
    print("[P-STABILITY] Testing azimuth stability from P pick")
    print("=" * 70)

    P_test = event["P"]


    P_WINDOWS = [
        0.1,
        0.25,
        0.50,
        0.75,
        1.00,
        1.50,
        2.00,
        2.50,
        3.00,
        4.00,
        5.00, 6.0, 7.0, 8.0, 9.0, 10.0  ]

    bands = get_band_components(arrays)

    for band in ("B", "H"):

        if band not in bands:
            print(
                f"[P-STABILITY] No complete {band} band available"
            )
            continue

        keys = bands[band]

        Nsig = arrays[keys["N"]]["signal"]
        Esig = arrays[keys["E"]]["signal"]
        Zsig = arrays[keys["Z"]]["signal"]

        time_arr = arrays[keys["Z"]]["time"]

        print(
            f"\n[P-STABILITY] Event {event_index + 1} | "
            f"Band {band}"
        )

        result = calculate_p_azimuth_stability(
            N=Nsig,
            E=Esig,
            Z=Zsig,
            time_arr=time_arr,
            P=P_test,
            fs=100.0,
            window_lengths=P_WINDOWS
        )

        event.setdefault(
            "p_azimuth_stability",
            {}
        )

        event["p_azimuth_stability"][band] = result

        # Plot
        plot_p_azimuth_stability(
            result=result,
            P=P_test,
            event_index=event_index + 1,
            band=band,
            output_folder=plot_output_folder
        )

    event["p"] = event["P"]
    event["s"] = event["S"]
    event["F"] = event.get("end")

    print(f"[INFO] Updated picks P={P} S={S}")

    single_event = [event]

    B_file = os.path.join(
        azimuth_output_folder,
        f"event_{event_index + 1:03d}_B_polar.npy"
    )

    H_file = os.path.join(
        azimuth_output_folder,
        f"event_{event_index + 1:03d}_H_polar.npy"
    )


    azimuth_pick = str(
        event.get("azimuth_pick", "A")
    ).strip().upper()

    if azimuth_pick == "M":


        print(
            f"[AZIMUTH] Manual pick selected -> "
            f"using stored azimuth = {event['azimuth']:.1f}°"
        )

    else:


        print("[AZIMUTH] Automatic pick selected")

        if os.path.exists(B_file) or os.path.exists(H_file):

            print("[INFO] Using existing azimuth arrays")

            event = recompute_azimuth_from_saved(
                event,
                event_index,
                azimuth_output_folder
            )

        else:

            print("[INFO] No saved azimuth arrays - recomputing")

            single_event, azimuth_diagnostics = process_azimuth_event(
                single_event,
                arrays,
                fs=100.0,
                preEventTime=30.0,
                postEventTime=30.0,
                range_deg=20.0,
                output_folder=azimuth_output_folder,
                event_index=event_index
            )

            event = single_event[0]

    print(
        f"[INFO] Final azimuth = {event['azimuth']:.1f}° "
        f"({azimuth_pick})"
    )

    save_azimuth_data(
        event,
        event_index,
        plot_output_folder
    )



    locate_event(event, station_lat=currentLatitude, station_lon=currentLongitude)

    print(f"[INFO] Location {event['latitude']:.4f} {event['longitude']:.4f}")

    event["md"] = getMd(event)

    distance_km = event.get("distance_km")

    A_n = get_amplitude(
        arrays["RAW_N"]["trace"],
        inventory,
        event["start"],
        event["end"]
    )

    A_e = get_amplitude(
        arrays["RAW_E"]["trace"],
        inventory,
        event["start"],
        event["end"]
    )

    A_mm = max(A_n, A_e)

    event["ml"] = getMl(
        A_mm=A_mm,
        distance_km=distance_km,
        depth_km=15.0
    )

    print(
        f"[INFO] Md={event['md']:.2f} "
        f"ML={event['ml']:.2f} "
        f"A_N={A_n:.3f} mm "
        f"A_E={A_e:.3f} mm "
        f"Dist={distance_km:.1f} km"
        f"Origin={event['origin']:.2f} seconds"

    )

    plot_event_map(
        event,
        currentLatitude,
        currentLongitude,
        evt_index=event_index,
        output_folder=plot_output_folder
    )

    save_catalog(
        true_events,
        csv_file,
        fieldnames=original_fieldnames
    )

    print("[INFO] Recalculation complete")

