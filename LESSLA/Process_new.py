import sys
import traceback

def main():



    import os
    import shutil
    import datetime
    from obspy import UTCDateTime, Stream
    from obspy.clients.fdsn import Client
    import numpy as np
    import argparse
    from obspy import read_inventory
    from pathlib import Path

########## Insert archive folder path:
    archive_folder = Path(r"/LESSLA\archive")
    #################################


    parser = argparse.ArgumentParser()
    parser.add_argument("--station", default="WDD")
    parser.add_argument("--date", default="yesterday")
    parser.add_argument("--use-stored", action="store_true")

    args = parser.parse_args()
    S = args.station.upper()

    BASE_DIR = Path(__file__).resolve().parent
    download_folder = BASE_DIR / "newdata"
    data_folder = BASE_DIR / "data"
    output_array_folder = BASE_DIR / "output_1"

    response_folder = BASE_DIR / "instrument response"
    inventory = read_inventory(
        os.path.join(response_folder, f"{S}_response.xml")
    )

    print(f"[INFO] Loaded instrument response for {S}")

    local_folder= archive_folder


    if args.date.lower() == "yesterday":
        run_date = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        run_date = args.date


    run_date_obj = datetime.datetime.strptime(run_date, "%Y-%m-%d").date()

    run_year = str(run_date_obj.year)
    run_jday = f"{run_date_obj.timetuple().tm_yday:03d}"

    print(f"[INFO] run_year = {run_year}")
    print(f"[INFO] run_jday = {run_jday}")

    run_output_folder = os.path.join(
        output_array_folder,
        f"{run_date}_{S}"
    )

    trigger_output_folder = os.path.join(run_output_folder, "triggers")
    plot_output_folder = os.path.join(run_output_folder, "plots")
    report_output_folder  = os.path.join(run_output_folder, "reports")
    data_output_folder = os.path.join(run_output_folder, "data")
    azimuth_output_folder = os.path.join(run_output_folder, "azimuth")

    for folder in [
        run_output_folder,
        data_output_folder,
        trigger_output_folder,
        plot_output_folder,
        plot_output_folder,
        report_output_folder,
        azimuth_output_folder,
    ]:
        os.makedirs(folder, exist_ok=True)




    def prepare_local_mseed(folder, target_folder, station, year, jday):

        empty_folder(target_folder)

        copied = []

        for fname in os.listdir(folder):

            if station not in fname:
                continue

            if year not in fname:
                continue

            if f".{jday}" not in fname:
                continue

            src = os.path.join(folder, fname)
            dst = os.path.join(target_folder, fname)

            shutil.copy2(src, dst)
            copied.append(fname)

        # print("[INFO] Copied local files:")
        for f in copied:
            print(f"   {f}")

        channels = {"HHE", "HHN", "HHZ"}
        found = {
            ch
            for f in copied
            for ch in channels
            if ch in f
        }

        return found == channels

    def prepare_seiscomp_mseed(archive_root,
                               target_folder,
                               station,
                               year,
                               jday):

        empty_folder(target_folder)

        network = "ML" if station in ["MSDA", "XLND", "CBH9", "HQIM", "MELT", "QALA", "UMGC", "XROB"] else "MN"

        channels = ["HHZ", "HHN", "HHE"]
        copied = []

        for cha in channels:

            fname = f"{network}.{station}..{cha}.D.{year}.{jday}"

            src = (
                Path(archive_root)
                / year
                / network
                / station
                / f"{cha}.D"
                / fname
            )

            if src.exists():

                shutil.copy2(src, Path(target_folder) / fname)

                copied.append(cha)

        return len(copied) == 3


    def empty_folder(folder_path):
        if os.path.exists(folder_path):
            for f in os.listdir(folder_path):
                fp = os.path.join(folder_path, f)
                try:
                    if os.path.isfile(fp) or os.path.islink(fp):
                        os.unlink(fp)
                    else:
                        shutil.rmtree(fp)
                except Exception as e:
                    print(f" Could not delete {fp}: {e}")
        else:
            os.makedirs(folder_path)

    def download_data(station, date_str):
        network = "ML" if station in ["MSDA", "XLND", "CBH9", "HQIM", "MELT", "QALA", "UMGC", "XROB"] else "MN"
        if date_str.lower() == "yesterday":
            date = datetime.date.today() - datetime.timedelta(days=1)
        else:
            date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()

        empty_folder(download_folder)
        client = Client("INGV")
        channels = ["HHZ", "HHN", "HHE"]
        stream = Stream()
        starttime = UTCDateTime(date)
        endtime = starttime + 24 * 3600

        print(f" Downloading {station} ({network}) data for {date}...")
        for cha in channels:
            try:
                tr = client.get_waveforms(network, station, "", cha, starttime, endtime)
                stream += tr
                path = os.path.join(download_folder, f"{station}_{cha}_{date}.mseed")
                tr.write(path, format="MSEED")
                print(f"  Saved {path}")
            except Exception as e:
                print(f"  Could not download {cha}: {e}")

        if stream:
            merged_path = os.path.join(download_folder, f"{station}_ALL_{date}.mseed")
            stream.write(merged_path, format="MSEED")
            print(f" Combined all channels into {merged_path}")

        return download_folder

    if args.use_stored:

        mseed_folder = data_folder

    elif prepare_seiscomp_mseed(
            archive_folder,
            download_folder,
            S,
            run_year,
            run_jday):

        print("[INFO] Found MiniSEED files in SeisComP archive")
        mseed_folder = download_folder

    elif prepare_local_mseed(
            local_folder,
            download_folder,
            S,
            run_year,
            run_jday):

        print(f"[INFO] Found existing MiniSEED files for {S}")
        mseed_folder = download_folder

    else:

        print("[INFO] No local data found. Downloading...")
        mseed_folder = download_data(S, run_date)

    print(f"Data folder ready: {mseed_folder}")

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





    if S not in STATIONS:
        raise ValueError(f"Unknown station: {S}")

    station = STATIONS[S]

    currentLatitude  = station["lat"]
    currentLongitude = station["lon"]


    from step_1_array import process_mseed_to_numpy

    from step_3_trigger import run_trigger_detection_in_memory
    from picks import run_picks

    t_start = 0
    t_end = 86400

    arrays = process_mseed_to_numpy(mseed_folder, station=S, save=False)


    for key, arr in arrays.items():
        outpath = os.path.join(data_output_folder, f"{key}.npy")
        np.save(outpath, arr)
        print(f"  Saved {outpath}")


    day_events, true_events = run_trigger_detection_in_memory(
        arrays_dict=arrays,
        output_folder= trigger_output_folder,
        t_start=t_start,
        t_end=t_end
    )

    picks = run_picks(arrays, true_events, output_folder= plot_output_folder, t_start=t_start, t_end=t_end)



    from azimuth_estimation import process_azimuth_event

    true_events, azimuth_diagnostics = process_azimuth_event(
        true_events,
        arrays,
        fs=100.0,
        preEventTime=30.0,
        postEventTime=30.0,
        range_deg=20.0,
        output_folder=azimuth_output_folder
    )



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


    def locate_event(event, station_lat, station_lon, v_near_surface=2.5):

        P  = event.get("P")
        S  = event.get("S")
        az = event.get("azimuth")



        if P is None or S is None or not np.isfinite(az):
            event["latitude"] = np.nan
            event["longitude"] = np.nan
            return event

        dt = S - P
        if dt <= 0:
            event["latitude"] = np.nan
            event["longitude"] = np.nan
            return event


        distance_km = 0.0426 * dt * dt + 7.5882 * dt

        event["distance_km"] = distance_km

        event["origin"] = P - 1.3482 * dt
        event["t0"] = event["origin"]

        R = 6371.0

        b    = distance_km / R
        lat1 = np.deg2rad(station_lat)
        lon1 = np.deg2rad(station_lon)
        azr  = np.deg2rad(az)

        lat2 = np.arcsin(
            np.sin(lat1) * np.cos(b) +
            np.cos(lat1) * np.sin(b) * np.cos(azr)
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


    for event in true_events:

        locate_event(
            event,
            station_lat=currentLatitude,
            station_lon=currentLongitude

        )

    def getMd(event):
        P = event.get("P")
        F = event.get("F")

        if P is None or F is None:
            return np.nan

        duration = F - P
        if duration <= 0:
            return np.nan

        Md = 2.58 * np.log10(duration) - 1.86
        return Md
    for event in true_events:

        event["Md"] = getMd(event)

        distance_km = event.get("distance_km")

        from ml import get_amplitude, getMl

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

        event["Ml"] = getMl(
            A_mm=A_mm,
            distance_km=distance_km,
            depth_km=15.0
        )






    import csv
    from datetime import datetime

    def write_true_event_catalog(true_events, output_folder, station_name, date_str=None):
        os.makedirs(output_folder, exist_ok=True)

        outfile = os.path.join(
            output_folder,
            f"true_event_catalog_{station_name}_{run_date}.csv"
        )

        field_map = {
            "start": "start",
            "p": "P",
            "s": "S",
            "f": "F",
            "Duration": "duration",
            "azimuth": "azimuth",
            "distance_km": "distance_km",
            "latitude": "latitude",
            "longitude": "longitude",
            "region": "region",
            "origin": "origin",
            "t0": "t0",
            "horizontal_max_amp": "horizontal_max_amp",
            "snr": "snr",
            "md": "Md",
            "ml": "Ml",
            "channels": "channels",
            "classification": "classification",
            "preliminaryType": "preliminary_type",
        }

        with open(outfile, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=field_map.keys())
            writer.writeheader()

            for ev in true_events:
                row = {}
                for csv_key, ev_key in field_map.items():
                    val = ev.get(ev_key, np.nan)

                    if isinstance(val, set):
                        val = ",".join(sorted(val))

                    elif isinstance(val, (int, float)) and not np.isnan(val):
                        val = f"{val:.2f}"

                    row[csv_key] = val

                writer.writerow(row)




    write_true_event_catalog(
        true_events=true_events,
        output_folder=report_output_folder,
        station_name=S,
        date_str=run_date
    )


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


    for i, event in enumerate(true_events):
        plot_event_map(
            event,
            station_lat=currentLatitude,
            station_lon=currentLongitude,
            evt_index=i,  output_folder= plot_output_folder
        )

if __name__ == "__main__":
    try:
        main()
        sys.exit(0)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
