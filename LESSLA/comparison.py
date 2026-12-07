import os
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import geopandas as gpd
import xarray as xr
from openpyxl import load_workbook
from openpyxl.styles import Font, Alignment
from scipy.optimize import least_squares

################################
#insert date
DATE = "2026-09-02"

# insert origin time (UTC)
TARGET_TIME = "01:50:00"

#this represents the allowed tolerance (the +-) in the origin time
TIME_TOLERANCE = 3600

# script based on the origin time
TIME_FIELD = "origin"
###################



BASE_DIR = Path(__file__).resolve().parent

OUTPUT_DIR = BASE_DIR / "output_1"

BATHYMETRY_FILE = (
    BASE_DIR
    / "GEBCO_19_Aug_2026_51c7a8938668"
    / "gebco_2026_sub_ice_n38.0_s32.0_w12.0_e17.0.nc"
)

WORLD = gpd.read_file(
    "https://naturalearth.s3.amazonaws.com/"
    "10m_physical/ne_10m_coastline.zip"
)

print(
    f"Coastline loaded: {len(WORLD)} features"
)



STATIONS = {
    "WDD":  {"lat": 35.8373,   "lon": 14.5242},
    "MSDA": {"lat": 35.901233, "lon": 14.483952},
    "XLND": {"lat": 36.032335, "lon": 14.22011},
    "CBH9": {"lat": 36.0140,   "lon": 14.3314},
    "HQIM": {"lat": 35.8276,   "lon": 14.4427},
    "MELT": {"lat": 35.9747,   "lon": 14.3427},
    "QALA": {"lat": 36.0356,   "lon": 14.3114},
    "UMGC": {"lat": 36.0341,   "lon": 14.2649},
    "XROB": {"lat": 35.8432,   "lon": 14.5675},
}


STATION_COLOURS = {
    "XLND": "tab:blue",
    "WDD":  "tab:orange",
    "QALA": "tab:green",
    "MSDA": "tab:red",
    "HQIM": "tab:purple",
    "CBH9": "tab:brown",
    "MELT": "tab:pink",
    "UMGC": "tab:olive",
    "XROB": "tab:cyan",
}


def time_to_seconds(time_string):

    h, m, s = map(
        int,
        time_string.split(":")
    )

    return (
        h * 3600 +
        m * 60 +
        s
    )


def seconds_to_time(seconds):

    base = datetime.strptime(
        DATE,
        "%Y-%m-%d"
    )

    dt = (
        base +
        timedelta(
            seconds=float(seconds)
        )
    )

    return dt.strftime(
        "%Y-%m-%d %H:%M:%S.%f"
    )[:-3]


target_seconds = time_to_seconds(
    TARGET_TIME
)


print()
print("=" * 70)
print("LESSLA MULTI-STATION EVENT COMPARISON")
print("=" * 70)

print(
    f"Date:            {DATE}"
)

print(
    f"Requested UTC:   {TARGET_TIME}"
)

print(
    f"Target seconds:  {target_seconds:.2f}"
)

print(
    f"Tolerance:       ±{TIME_TOLERANCE} seconds"
)

print()


def find_station_folders():

    folders = []

    if not OUTPUT_DIR.exists():

        print(
            f"ERROR: Output directory does not exist:\n"
            f"{OUTPUT_DIR}"
        )

        return folders

    for folder in OUTPUT_DIR.iterdir():

        if not folder.is_dir():
            continue

        if folder.name.startswith(DATE):

            folders.append(folder)

    return sorted(folders)


station_folders = find_station_folders()


if not station_folders:

    print(
        f"ERROR: No folders found for {DATE}"
    )

    raise SystemExit


print("Folders found:")

for folder in station_folders:

    print(
        f"  {folder.name}"
    )

print()


def find_catalogue_csv(folder):

    candidates = list(
        folder.rglob("*.csv")
    )

    catalogue_candidates = [

        f for f in candidates

        if "catalog" in f.name.lower()

    ]

    if not catalogue_candidates:

        return None

    return catalogue_candidates[0]


observations = []


for folder in station_folders:

    station = None

    folder_upper = (
        folder.name.upper()
    )

    # Sort by length so station codes are checked
    # cleanly if one happens to be contained in another.
    for possible_station in sorted(
        STATIONS.keys(),
        key=len,
        reverse=True
    ):

        if possible_station in folder_upper:

            station = possible_station

            break


    if station is None:

        print(
            f"[WARNING] Could not determine "
            f"station from {folder.name}"
        )

        continue


    csv_file = find_catalogue_csv(
        folder
    )


    if csv_file is None:

        print(
            f"[WARNING] No catalogue found "
            f"for {station}"
        )

        continue


    print(
        f"[INFO] Reading {station}: "
        f"{csv_file}"
    )


    try:

        df = pd.read_csv(
            csv_file
        )

    except Exception as e:

        print(
            f"[WARNING] Could not read "
            f"{csv_file}"
        )

        print(e)

        continue


    if TIME_FIELD not in df.columns:

        print(
            f"[WARNING] {station}: "
            f"'{TIME_FIELD}' column not found."
        )

        continue



    numeric_columns = [

        "origin",
        "start",
        "p",
        "s",
        "f",
        "Duration",
        "azimuth",
        "distance_km",
        "latitude",
        "longitude",
        "t0",
        "horizontal_max_amp",
        "snr",
        "md",
        "ml",
        "azimuth_auto"

    ]


    for column in numeric_columns:

        if column in df.columns:

            df[column] = pd.to_numeric(
                df[column],
                errors="coerce"
            )



    df = df[
        df[TIME_FIELD].notna()
    ].copy()


    if df.empty:

        print(
            f"[WARNING] {station}: "
            "no valid events."
        )

        continue



    df["time_difference"] = (

        df[TIME_FIELD] -
        target_seconds

    ).abs()


    best_index = (
        df["time_difference"]
        .idxmin()
    )


    event = df.loc[
        best_index
    ]


    difference = float(
        event["time_difference"]
    )


    if difference > TIME_TOLERANCE:

        print(
            f"[NO MATCH] {station}: "
            f"closest event is "
            f"{difference:.2f} s away"
        )

        continue



    if pd.isna(
        event.get("distance_km")
    ):

        print(
            f"[WARNING] {station}: "
            "matched event has no distance."
        )

        continue




    if pd.isna(
        event.get("azimuth")
    ):

        print(
            f"[WARNING] {station}: "
            "matched event has no azimuth."
        )

        continue


    event_data = event.to_dict()


    # Add our own comparison information
    event_data["station"] = station

    event_data["time_difference"] = (
        difference
    )

    event_data["csv_file"] = str(
        csv_file
    )


    # Add station coordinates
    event_data["station_lat"] = (
        STATIONS[station]["lat"]
    )

    event_data["station_lon"] = (
        STATIONS[station]["lon"]
    )


    observations.append(
        event_data
    )


    print(
        f"       Matched origin: "
        f"{seconds_to_time(event[TIME_FIELD])}"
    )

    print(
        f"       Δt: "
        f"{difference:.2f} s"
    )

    print(
        f"       Distance: "
        f"{float(event['distance_km']):.2f} km"
    )

    print(
        f"       Azimuth: "
        f"{float(event['azimuth']):.2f}°"
    )

    print()



if not observations:

    print()
    print(
        "No matching events were found."
    )

    raise SystemExit


obs = pd.DataFrame(
    observations
)


obs = obs.sort_values(
    "origin"
).reset_index(
    drop=True
)


print()
print("=" * 70)
print("MATCHED EVENTS")
print("=" * 70)


display_columns = [

    "station",
    "origin",
    "time_difference",
    "distance_km",
    "azimuth",
    "latitude",
    "longitude"

]


print(
    obs[
        [
            c for c in display_columns
            if c in obs.columns
        ]
    ].to_string(
        index=False
    )
)


print()
print("Matched origin times:")


for _, row in obs.iterrows():

    print(

        f"  {row['station']:5s} "

        f"{seconds_to_time(row['origin'])} "

        f"(Δt = "
        f"{row['time_difference']:.2f} s)"

    )



average_origin = obs[
    "origin"
].mean()


average_origin_time = seconds_to_time(
    average_origin
)


print()
print(
    f"Average origin time: "
    f"{average_origin_time}"
)



mean_lat = np.mean([

    STATIONS[s]["lat"]

    for s in obs["station"]

])


km_per_deg_lat = 111.32

km_per_deg_lon = (

    111.32 *
    np.cos(
        np.deg2rad(
            mean_lat
        )
    )

)


def station_xy(station):

    lat = STATIONS[station]["lat"]

    lon = STATIONS[station]["lon"]

    x = lon * km_per_deg_lon

    y = lat * km_per_deg_lat

    return x, y


def distance_residuals(
    epicentre
):

    epic_x, epic_y = epicentre

    residual = []


    for _, row in obs.iterrows():

        station = row["station"]

        observed_distance = (
            row["distance_km"]
        )


        sx, sy = station_xy(
            station
        )


        calculated_distance = np.sqrt(

            (epic_x - sx) ** 2 +

            (epic_y - sy) ** 2

        )


        residual.append(

            calculated_distance -
            observed_distance

        )


    return residual


initial_x = np.mean([

    station_xy(s)[0]

    for s in obs["station"]

])


initial_y = np.mean([

    station_xy(s)[1]

    for s in obs["station"]

])


result = least_squares(

    distance_residuals,

    [
        initial_x,
        initial_y
    ]

)


epic_x, epic_y = result.x


epic_lon = (

    epic_x /
    km_per_deg_lon

)


epic_lat = (

    epic_y /
    km_per_deg_lat

)


residuals = np.array(

    distance_residuals(
        result.x
    )

)


rms = np.sqrt(

    np.mean(
        residuals ** 2
    )

)


# Add calculated values to observations
obs["fitted_distance_km"] = (
    np.nan
)

obs["distance_residual_km"] = (
    np.nan
)


for i in range(len(obs)):

    obs.loc[
        i,
        "fitted_distance_km"
    ] = (
        obs.loc[i, "distance_km"]
        + residuals[i]
    )

    obs.loc[
        i,
        "distance_residual_km"
    ] = residuals[i]


print()
print("=" * 70)
print("BEST-FIT EPICENTRE")
print("=" * 70)


print(
    f"Latitude :  {epic_lat:.5f}° N"
)

print(
    f"Longitude:  {epic_lon:.5f}° E"
)

print(
    f"Distance RMS residual: "
    f"{rms:.2f} km"
)

print(
    f"Stations used: "
    f"{len(obs)}"
)


print()
print("Station residuals:")


for i, (_, row) in enumerate(
    obs.iterrows()
):

    print(

        f"  {row['station']:5s} "
        f"{residuals[i]:+8.2f} km"

    )



print()
print("=" * 70)
print("EXPORTING EXCEL")
print("=" * 70)


excel_file = (

    BASE_DIR /

    f"event_station_parameters_"
    f"{DATE}_"
    f"{TARGET_TIME.replace(':', '')}.xlsx"

)



station_excel = obs.copy()



station_excel["origin_utc"] = (

    station_excel["origin"]
    .apply(seconds_to_time)

)



preferred_columns = [

    # Station information
    "station",
    "station_lat",
    "station_lon",

    # Event timing
    "origin_utc",
    "origin",
    "time_difference",

    # Picks
    "start",
    "p",
    "s",
    "f",
    "Duration",

    # Location
    "azimuth",
    "azimuth_auto",
    "distance_km",
    "fitted_distance_km",
    "distance_residual_km",
    "latitude",
    "longitude",
    "region",
    "t0",

    # Magnitude / amplitude
    "horizontal_max_amp",
    "snr",
    "md",
    "ml",

    # Classification
    "channels",
    "classification",
    "preliminaryType",
    "Type",
    "Quality",

    # Source
    "csv_file",

]



remaining_columns = [

    column

    for column in station_excel.columns

    if column not in preferred_columns

]


excel_columns = (

    [
        column
        for column in preferred_columns
        if column in station_excel.columns
    ]

    +

    remaining_columns

)


station_excel = station_excel[
    excel_columns
]



summary = pd.DataFrame([

    {

        "Date":
            DATE,

        "Target UTC":
            TARGET_TIME,

        "Average origin UTC":
            average_origin_time,

        "Average origin seconds":
            average_origin,

        "Stations used":
            len(obs),

        "Best-fit latitude":
            epic_lat,

        "Best-fit longitude":
            epic_lon,

        "RMS distance residual (km)":
            rms,

    }

])


try:

    with pd.ExcelWriter(
        excel_file,
        engine="openpyxl"
    ) as writer:

        station_excel.to_excel(

            writer,

            sheet_name="Station Observations",

            index=False

        )


        summary.to_excel(

            writer,

            sheet_name="Event Summary",

            index=False

        )


except Exception as e:

    print()
    print(
        "ERROR writing Excel file:"
    )

    print(e)

    raise SystemExit



try:

    workbook = load_workbook(
        excel_file
    )


    for worksheet in workbook.worksheets:

        # Freeze header
        worksheet.freeze_panes = "A2"


        # Header formatting
        for cell in worksheet[1]:

            cell.font = Font(
                bold=True
            )

            cell.alignment = Alignment(
                horizontal="center",
                vertical="center"
            )


        # Auto-size columns
        for column_cells in worksheet.columns:

            max_length = 0

            column_letter = (
                column_cells[0].column_letter
            )


            for cell in column_cells:

                try:

                    value_length = len(
                        str(cell.value)
                    )

                    max_length = max(
                        max_length,
                        value_length
                    )

                except Exception:

                    pass


            worksheet.column_dimensions[
                column_letter
            ].width = min(
                max_length + 2,
                35
            )


    workbook.save(
        excel_file
    )


except Exception as e:

    print()
    print(
        "WARNING: Excel was created but "
        "could not be formatted."
    )

    print(e)


print()
print(
    "Excel file saved successfully:"
)

print(
    excel_file
)



print()
print("=" * 70)
print("LOADING GEBCO BATHYMETRY")
print("=" * 70)


print(
    BATHYMETRY_FILE
)


try:

    gebco = xr.open_dataset(
        BATHYMETRY_FILE
    )


    if "elevation" in gebco:

        elevation = gebco[
            "elevation"
        ]

    elif "z" in gebco:

        elevation = gebco[
            "z"
        ]

    else:

        raise ValueError(
            "Could not find elevation variable "
            "in GEBCO file."
        )


    print(
        "GEBCO loaded successfully."
    )


except Exception as e:

    print(
        "ERROR loading GEBCO:"
    )

    print(e)

    raise SystemExit



lon_name = None
lat_name = None


for name in [
    "lon",
    "longitude"
]:

    if name in elevation.coords:

        lon_name = name

        break


for name in [
    "lat",
    "latitude"
]:

    if name in elevation.coords:

        lat_name = name

        break


if lon_name is None or lat_name is None:

    print(
        "ERROR: Could not identify "
        "GEBCO longitude/latitude coordinates."
    )

    raise SystemExit


gebco_lon = elevation[
    lon_name
].values


gebco_lat = elevation[
    lat_name
].values



max_distance = (
    obs["distance_km"]
    .max()
)


margin_lat = (

    max_distance /
    111.32 *
    1.35

)


margin_lon = (

    max_distance /
    (
        111.32 *
        np.cos(
            np.deg2rad(
                mean_lat
            )
        )
    ) *
    1.35

)


station_lats = [

    STATIONS[s]["lat"]

    for s in obs["station"]

]


station_lons = [

    STATIONS[s]["lon"]

    for s in obs["station"]

]


min_lon = (
    min(station_lons) -
    margin_lon
)

max_lon = (
    max(station_lons) +
    margin_lon
)

min_lat = (
    min(station_lats) -
    margin_lat
)

max_lat = (
    max(station_lats) +
    margin_lat
)


min_lon = max(
    min_lon,
    float(gebco_lon.min())
)

max_lon = min(
    max_lon,
    float(gebco_lon.max())
)

min_lat = max(
    min_lat,
    float(gebco_lat.min())
)

max_lat = min(
    max_lat,
    float(gebco_lat.max())
)



print()
print(
    "Preparing bathymetry subset..."
)


lon_mask = (

    (gebco_lon >= min_lon) &
    (gebco_lon <= max_lon)

)


lat_mask = (

    (gebco_lat >= min_lat) &
    (gebco_lat <= max_lat)

)


elevation_subset = elevation.sel(

    {

        lon_name:
            gebco_lon[lon_mask],

        lat_name:
            gebco_lat[lat_mask]

    }

)


bath_lon = elevation_subset[
    lon_name
].values


bath_lat = elevation_subset[
    lat_name
].values


bath_z = elevation_subset.values


print(
    f"Bathymetry subset: "
    f"{bath_z.shape}"
)



fig, ax = plt.subplots(
    figsize=(10, 10)
)


ax.set_xlim(
    min_lon,
    max_lon
)


ax.set_ylim(
    min_lat,
    max_lat
)



bath_z_plot = np.ma.masked_where(
    bath_z >= 0,
    bath_z
)


mesh = ax.pcolormesh(

    bath_lon,
    bath_lat,
    bath_z_plot,

    cmap="Blues_r",

    shading="auto",

    alpha=0.85,

    zorder=0

)



WORLD.plot(

    ax=ax,

    color="black",

    linewidth=0.8,

    zorder=2

)



cbar = plt.colorbar(
    mesh,
    ax=ax,
    shrink=0.75,
    pad=0.03
)


cbar.set_label(
    "Bathymetry (m)"
)



theta = np.linspace(

    0,
    2 * np.pi,
    360

)


for _, row in obs.iterrows():

    station = row["station"]


    distance_km = float(
        row["distance_km"]
    )


    azimuth = float(
        row["azimuth"]
    )


    station_lat = (
        STATIONS[station]["lat"]
    )


    station_lon = (
        STATIONS[station]["lon"]
    )


    colour = STATION_COLOURS.get(
        station,
        "black"
    )



    r_lat = (

        distance_km /
        111.32

    )


    r_lon = (

        distance_km /
        (
            111.32 *
            np.cos(
                np.deg2rad(
                    station_lat
                )
            )
        )

    )




    circle_lat = (

        station_lat +
        r_lat *
        np.sin(theta)

    )


    circle_lon = (

        station_lon +
        r_lon *
        np.cos(theta)

    )


    ax.plot(

        circle_lon,
        circle_lat,

        color=colour,

        linestyle="--",

        linewidth=2.0,

        alpha=0.75,

        label=(
            f"{station} "
            f"{distance_km:.1f} km"
        ),

        zorder=4

    )




    az_rad = np.deg2rad(
        azimuth
    )


    event_lat = (

        station_lat +

        r_lat *
        np.cos(az_rad)

    )


    event_lon = (

        station_lon +

        r_lon *
        np.sin(az_rad)

    )


    ax.annotate(

        "",

        xy=(
            event_lon,
            event_lat
        ),

        xytext=(
            station_lon,
            station_lat
        ),

        arrowprops=dict(

            arrowstyle="->",

            color=colour,

            linewidth=2.5,

            mutation_scale=15

        ),

        zorder=7

    )




    ax.scatter(

        station_lon,
        station_lat,

        color=colour,

        s=110,

        marker="^",

        edgecolor="black",

        linewidth=0.8,

        zorder=10

    )



    ax.scatter(

        event_lon,
        event_lat,

        color=colour,

        s=45,

        marker="o",

        edgecolor="black",

        linewidth=0.5,

        zorder=9

    )


ax.scatter(

    epic_lon,
    epic_lat,

    color="black",

    marker="*",

    s=400,

    edgecolor="white",

    linewidth=1.5,

    zorder=20

)




ax.annotate(

    (
        "Best-fit epicentre\n"
        f"{epic_lat:.4f}°N, "
        f"{epic_lon:.4f}°E"
    ),

    xy=(
        epic_lon,
        epic_lat
    ),

    xytext=(
        25,
        20
    ),

    textcoords="offset points",

    fontsize=10,

    weight="bold",

    color="black",

    ha="left",

    va="bottom",

    bbox=dict(

        boxstyle="round,pad=0.4",

        facecolor="white",

        edgecolor="black",

        alpha=0.9

    ),

    arrowprops=dict(

        arrowstyle="-",

        color="black",

        linewidth=1.0

    ),

    zorder=21

)


ax.grid(

    linestyle="--",

    linewidth=0.5,

    alpha=0.6

)


ax.set_xlabel(
    "Longitude (°E)"
)


ax.set_ylabel(
    "Latitude (°N)"
)


ax.set_title(

    (

        "LESSLA Multi-Station "
        "Location Comparison\n"

        f"{DATE} "
        f"{average_origin_time} UTC"

    ),

    fontsize=15,

    pad=15

)



ax.legend(

    loc="upper left",

    fontsize=9,

    framealpha=0.9

)



output_file = (

    BASE_DIR /

    f"event_comparison_"
    f"{DATE}_"
    f"{TARGET_TIME.replace(':', '')}.png"

)


print()
print(
    "Saving map to:"
)

print(
    output_file
)


try:

    fig.savefig(

        output_file,

        dpi=300,

        bbox_inches="tight"

    )

    print(
        "Map saved successfully."
    )


except Exception as e:

    print(
        "Could not save map:"
    )

    print(e)



print()
print("=" * 70)
print("COMPLETE")
print("=" * 70)

print()
print(
    f"Excel: {excel_file}"
)

print(
    f"Map:   {output_file}"
)

print()

plt.show()
